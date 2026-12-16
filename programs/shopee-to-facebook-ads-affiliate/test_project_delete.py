"""Typed confirmation, active-job protection and late-save deletion races."""
from pathlib import Path
from tempfile import TemporaryDirectory
import time
import unittest
from unittest.mock import patch

import core
import studio
import start
import project_delete


class ProjectDeletion(unittest.TestCase):
    def setUp(self):
        temp=TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        for obj,name,value in ((core,"ROOT",self.root),(core,"DATA",self.root/"projects"),
                               (studio,"DATA",self.root/"projects")):
            mock=patch.object(obj,name,value)
            mock.start()
            self.addCleanup(mock.stop)
        self.key="a"*12
        self.d=core.project(self.key)
        self.draft=dict(mode="codex",n=2,keyword="ของขวัญ")
        start.save_draft(dict(id=self.key,state=self.draft,modified=int(time.time()*1000)))

    def delete(self,confirmation=None):
        return start.action(dict(op="deleteProject",id=self.key,
            confirmation=confirmation if confirmation is not None else "ลบ #aaaa"))

    def test_wrong_confirmation_and_other_project_untouched(self):
        other=core.project("b"*12)
        core.write(other/"draft.json",core.read(self.d/"draft.json"))
        for word in ("", "ลบ", "ลบ #bbbb"):
            with self.assertRaises(ValueError):
                self.delete(word)
        self.assertTrue(self.d.exists())
        self.delete()
        self.assertTrue(other.exists())
        self.assertEqual([row["id"] for row in start.listing()],["b"*12])

    def test_deleted_files_recoverable_and_delayed_save_cannot_recreate_job(self):
        (self.d/"image.jpg").write_bytes(b"image")
        self.delete()
        marker=core.read(core.DATA/".deleted"/(self.key+".json"))
        self.assertEqual((core.DATA/".trash"/marker["folder"]/"image.jpg").read_bytes(),b"image")
        self.assertFalse(self.d.exists())
        with self.assertRaisesRegex(ValueError,"ถูกลบ"):
            start.save_draft(dict(id=self.key,state=self.draft,modified=int(time.time()*1000)))
        with self.assertRaises(ValueError):
            studio.create(dict(mode="codex",keyword="new"),self.key)
        self.assertFalse(self.d.exists())

    def test_running_worker_cannot_be_deleted_but_live_meta_does_not_get_modified(self):
        core.update(self.d,state="running")
        with self.assertRaisesRegex(ValueError,"กำลังทำงาน"):
            self.delete()
        core.update(self.d,state="ready",watch=True)
        with patch.object(studio,"ACTIVE",{self.key}):
            with self.assertRaises(ValueError):
                self.delete()
        core.write(self.d/"published.json",dict(driver="meta-ui",id="123"))
        core.write(core.ROOT/"daily.json",dict(enabled=True,job=dict(id=self.key)))
        self.delete()
        self.assertFalse(core.read(core.ROOT/"daily.json")["enabled"])
        self.assertFalse(self.d.exists())

    def test_failed_move_keeps_original_and_allows_future_saves(self):
        with patch.object(Path,"rename",side_effect=PermissionError("file in use")):
            with self.assertRaises(PermissionError):
                self.delete()
        self.assertTrue(self.d.exists())
        self.assertEqual(core.project(self.key),self.d)
        self.assertFalse((core.DATA/".deleted"/(self.key+".json")).exists())
