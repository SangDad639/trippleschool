import json
import threading
import unittest
from unittest.mock import MagicMock,patch
from facebook_pages import collect_pages,read_pages,normalize_pages,SCROLL_JS,PICTURES_JS

class FacebookPagesTests(unittest.TestCase):
    def test_resolves_vanity_ignores_owner_groups_and_notifications(self):
        page=MagicMock()
        dom=MagicMock()
        dom.discover_js.return_value="discover"
        rows=[
            {"kind":"page","id":"","vanity":"clean-page","name":"Page A"},
            {"kind":"page","id":"123","name":"Owner"},
            {"kind":"group","id":"888","name":"Group"},
            {"kind":"page","id":"777","name":"ยังไม่ได้อ่าน บุคคลอื่น ติดตามคุณ 5 ชั่วโมง"}]
        page.evaluate.side_effect=lambda script:{"clean-page":"https://scontent.fbcdn.net/image.jpg"} if script==PICTURES_JS else json.dumps(rows)
        resolver=MagicMock(return_value="456")
        cache={}
        found=read_pages(page,"123",cache,dom,resolver)
        self.assertEqual(found,[{"id":"456","name":"Page A","picture":"https://scontent.fbcdn.net/image.jpg"}])
        read_pages(page,"123",cache,dom,resolver)
        resolver.assert_called_once()
    def test_keeps_scanning_known_rows_while_list_can_scroll(self):
        page=MagicMock()
        # Several screens contain only known rows before the next batch appears.
        scans=[[{"id":"123","name":"A"}]]*7+[[{"id":"123","name":"A"},{"id":"456","name":"B"}]]*6
        count=0
        def read(*args):
            nonlocal count
            value=scans[min(count,len(scans)-1)]
            count+=1
            return value
        page.evaluate.side_effect=lambda script:{"moved":count<9,"loading":False}
        with patch("facebook_pages.read_pages",side_effect=read):
            progress=[]
            result=collect_pages(page,"999",progress.append,dom=MagicMock(),max_rounds=25)
        self.assertEqual([p["id"] for p in result["pages"]],["123","456"])
        self.assertTrue(result["pagesScanComplete"])
        self.assertIn("pages:2",progress)
        self.assertGreater(count,8)
    def test_does_not_claim_complete_while_loading_or_at_limit(self):
        page=MagicMock()
        page.evaluate.return_value={"moved":False,"loading":True}
        with patch("facebook_pages.read_pages",return_value=[{"id":"123","name":"Page"}]):
            result=collect_pages(page,"999",dom=MagicMock(),max_rounds=8)
        self.assertFalse(result["pagesScanComplete"])
    def test_keeps_loading_while_the_load_more_button_is_there(self):
        page=MagicMock()
        first=[{"id":"123","name":"A"}]
        scans=[first]*8+[first+[{"id":"456","name":"B"}]]*20
        count=0
        def read(*args):
            nonlocal count
            count+=1
            return scans[count-1]
        page.evaluate.side_effect=lambda script:{"moved":False,"loading":False,"more":count<9}
        with patch("facebook_pages.read_pages",side_effect=read):
            result=collect_pages(page,"999",dom=MagicMock(),max_rounds=25)
        self.assertEqual([p["id"] for p in result["pages"]],["123","456"])
        self.assertTrue(result["pagesScanComplete"])
    def test_looks_up_missing_ids_only_after_the_whole_list_is_read(self):
        page=MagicMock()
        order=[]
        rows=[{"kind":"page","id":"123","name":"A"},{"kind":"page","id":"","vanity":"b-page","name":"B"}]
        dom=MagicMock()
        dom.discover_js.return_value="discover"
        def evaluate(script):
            if script=="discover":return json.dumps(rows)
            if script==PICTURES_JS:return {}
            order.append("scroll")
            return {"moved":False,"loading":False,"more":False}
        page.evaluate.side_effect=evaluate
        def resolve(*args):
            order.append("resolve")
            return "456"
        with patch("facebook_pages.resolve_profile",side_effect=resolve):
            result=collect_pages(page,"999",dom=dom,max_rounds=25)
        self.assertEqual([p["id"] for p in result["pages"]],["123","456"])
        self.assertEqual(result["pagesUnresolved"],0)
        self.assertEqual(order.count("resolve"),1)
        self.assertEqual(order[-1],"resolve")
    def test_a_load_more_button_that_does_nothing_is_not_complete(self):
        page=MagicMock()
        page.evaluate.return_value={"moved":False,"loading":False,"more":True}
        with patch("facebook_pages.read_pages",return_value=[{"id":"123","name":"Page"}]) as read:
            result=collect_pages(page,"999",dom=MagicMock(),max_rounds=90)
        self.assertFalse(result["pagesScanComplete"])
        self.assertLess(read.call_count,20)
    def test_cancel_stops_scan(self):
        cancelled=threading.Event()
        cancelled.set()
        with self.assertRaises(InterruptedError):
            collect_pages(MagicMock(),"999",cancel=cancelled,dom=MagicMock())
    def test_empty_result_does_not_replace_roster(self):
        page=MagicMock()
        page.evaluate.return_value={"moved":False,"loading":False}
        with patch("facebook_pages.read_pages",return_value=[]):
            with self.assertRaisesRegex(RuntimeError,"อ่านเพจ"):
                collect_pages(page,"999",dom=MagicMock(),max_rounds=8)
    def test_normalizes_ids_and_picture_hosts(self):
        result=normalize_pages([{"id":123,"name":" A\n B ","picture":"http://127.0.0.1/private"}])
        self.assertEqual(result,[{"id":"123","name":"A B"}])
if __name__=="__main__":unittest.main()
