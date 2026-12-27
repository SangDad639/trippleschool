import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from engine import Engine
from shared_accounts import discover, import_connections

class SharedAccountsTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.root=Path(self.temp.name)
        self.engine=Engine(self.root/"new")
        self.shopee=self.root/"shopee"
        self.auto=self.root/"auto"
        self.profile=self.shopee/"profiles"/"persist-meta_ai-studio"
        (self.profile/"Default").mkdir(parents=True)
        (self.shopee/"profiles"/"connections-state.json").write_text(json.dumps({
            "ads":{"connected":True,"pages":[{"id":"123","name":"Page A"}]},
            "meta":{"connected":False}}),encoding="utf8")
        self.auto.mkdir()
        (self.auto/"facebook-pages-cache.json").write_text(json.dumps({
            "profile":str(self.profile),"account":{"person":"Owner","owner":"456",
            "pages":[{"id":"123","name":"Page A"},{"id":"789","name":"Page B"}]}}),encoding="utf8")
    def tearDown(self):
        self.engine.close();self.temp.cleanup()
    def found(self,**kwargs):
        return discover(self.shopee,self.auto)
    def test_same_profile_is_deduplicated_and_pages_merged(self):
        rows=self.found()
        self.assertEqual(len(rows),2)
        facebook=next(a for a in rows if a["service"]=="fb")
        self.assertEqual(len(facebook["pages"]),2)
        self.assertEqual(facebook["owner"],"456")
        self.assertEqual(facebook["name"],"Owner")
        self.assertFalse(next(a for a in rows if a["service"]=="ai")["connected"])
    def test_discovery_follows_existing_installation_when_executable_moves(self):
        data=self.root/"affiliate-link-post"/"data"
        shopee=self.root/"shopee-to-facebook-ads-affiliate"
        self.shopee.rename(shopee)
        discovered=discover(auto=self.auto,data_root=data)
        meta=next(a for a in discovered if a["service"]=="ai")
        self.assertEqual(Path(meta["sharedProfile"]),shopee/"profiles"/"persist-meta_ai-studio")

    def test_repeat_import_preserves_removed_accounts_and_local_login_evidence(self):
        with patch("shared_accounts.discover",side_effect=self.found):
            self.assertEqual(import_connections(self.engine)["added"],2)
            account=self.engine.snapshot()["accounts"][0]
            with self.engine.lock:
                state=self.engine.get("state")
                state["accounts"][0].update(connected=False,error="login expired")
                self.engine.commit(state)
            self.assertEqual(import_connections(self.engine)["added"],0)
            self.assertEqual(self.engine.snapshot()["accounts"][0]["error"],"login expired")
            self.engine.action({"action":"deleteAccount","id":account["id"]})
            import_connections(self.engine)
            self.assertFalse(any(a["id"]==account["id"] for a in self.engine.snapshot()["accounts"]))
            self.engine.action({"action":"restoreAccount","id":account["id"]})
            self.assertEqual(len(self.engine.snapshot()["accounts"]),2)
            self.assertTrue((self.profile/"Default").is_dir())
    def test_live_page_refresh_is_not_replaced_by_old_import_cache(self):
        with patch("shared_accounts.discover",side_effect=self.found):
            import_connections(self.engine)
            with self.engine.lock:
                state=self.engine.get("state")
                account=next(a for a in state["accounts"] if a["service"]=="fb")
                account.update(pages=[{"id":str(i),"name":"Live Page "+str(i)} for i in range(30)],pagesCheckedAt=123)
                self.engine.commit(state)
            import_connections(self.engine)
        self.assertEqual(len(next(a for a in self.engine.snapshot()["accounts"] if a["service"]=="fb")["pages"]),30)
