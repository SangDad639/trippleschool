import importlib.util
from contextlib import nullcontext
import os
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

STAGE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('launch_guard',STAGE/'launch_guard.py')
guard=importlib.util.module_from_spec(spec);spec.loader.exec_module(guard)

@unittest.skipUnless(os.name == "nt", "Windows launcher")
class GuardTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.package=self.root/'package';self.package.mkdir()
        for name,data in {'VERSION':'0.3.8','app.js':'new app','start.py':'new backend'}.items():
            (self.package/name).write_text(data)
        self.proc=dict(pid=123,name='python.exe',command='"C:\\Python\\python.exe" -X utf8 start.py --open',created='pinned',children=0)
        self.channel=dict(id='demo',active=False,tasks=[],pilotLab={})
        (self.root/'demo').mkdir()
        self.save()
        self.live=[self.channel]
        self.info=None
        self.served=b'legacy app'
        def read(path):
            if path=='/app.js':return self.served
            if path=='/state':return json.dumps(self.live).encode()
            if self.info is not None:return json.dumps(self.info).encode()
            raise guard.urllib.error.HTTPError(path,404,'Not found',{},None)
        self.read=patch.object(guard,'get_bytes',side_effect=read).start()
        self.stop=patch.object(guard,'stop_verified').start()
        self.browser=patch.object(guard.webbrowser,'open').start()
        self.listen=patch.object(guard,'listener',side_effect=lambda:self.proc).start()
        patch.dict(guard.LEGACY,{guard.digest(self.served):'0.3.7'}).start()
        self.addCleanup(patch.stopall)

    def save(self):
        (self.root/'demo/state.json').write_text(json.dumps(self.channel),encoding='utf8')

    def test_idle_legacy_is_replaced_without_reusing_old_page(self):
        self.listen.side_effect=[self.proc,self.proc,None]
        self.assertFalse(guard.prepare(self.package,self.root))
        self.stop.assert_called_once_with(self.proc);self.browser.assert_not_called()

    def test_same_loaded_build_reuses_service(self):
        self.info=guard.build_info(self.package);self.served=(self.package/'app.js').read_bytes()
        self.assertTrue(guard.prepare(self.package,self.root))
        self.stop.assert_not_called();self.browser.assert_called_once()

    def test_no_listener_needs_new_service(self):
        self.listen.side_effect=[None]
        self.assertFalse(guard.prepare(self.package,self.root));self.stop.assert_not_called()

    def test_active_channel_and_voice_or_post_work_are_preserved(self):
        cases=[{'active':True},{'tasks':[{'state':'making'}]},{'tasks':[{'state':'sending'}]},
               {'tasks':[{'state':'pending'}]},{'tasks':[{'state':'ready','voiceRetry':True}]},
               {'pilot':{'state':'queued','preview':'working'}},
               {'pilotLab':{'editor':{'job':'x'}}},{'tasks':[{'editor':{'job':'x'}}]},
               {'tasks':[{'state':'queued','repairContinuation':True}]}]
        for changes in cases:
            with self.subTest(changes=changes):
                original=dict(self.channel)
                self.channel.update(changes);self.save()
                with self.assertRaises(RuntimeError):guard.prepare(self.package,self.root)
                self.channel.clear();self.channel.update(original)
        self.stop.assert_not_called()

    def test_saved_work_blocks_even_when_public_state_is_idle(self):
        self.live=[dict(self.channel)]
        self.channel['pilot']={'state':'making'};self.save()
        with self.assertRaises(RuntimeError):guard.prepare(self.package,self.root)
        self.stop.assert_not_called()

    def test_unknown_port_or_unrecognized_app_never_stopped(self):
        self.proc['name']='other.exe'
        with self.assertRaises(RuntimeError):guard.prepare(self.package,self.root)
        self.proc['name']='python.exe';self.served=b'unknown app'
        with self.assertRaises(RuntimeError):guard.prepare(self.package,self.root)
        self.stop.assert_not_called()

    def test_service_with_children_never_stopped(self):
        self.proc['children']=1
        with self.assertRaises(RuntimeError):guard.prepare(self.package,self.root)
        self.stop.assert_not_called()

    def test_changed_pid_never_stopped(self):
        self.listen.side_effect=[self.proc,{**self.proc,'pid':456}]
        with self.assertRaises(RuntimeError):guard.prepare(self.package,self.root)
        self.stop.assert_not_called()

    def test_different_data_directory_never_stopped(self):
        self.live=[]
        with self.assertRaises(RuntimeError):guard.prepare(self.package,self.root)
        self.stop.assert_not_called()

    def test_corrupt_state_never_stopped(self):
        (self.root/'demo/state.json').write_text('{bad')
        with self.assertRaises(ValueError):guard.prepare(self.package,self.root)
        self.stop.assert_not_called()

    def test_newer_loaded_version_cannot_be_downgraded(self):
        self.info={**guard.build_info(self.package),'version':'0.3.9','build':'different','app':guard.digest(self.served)}
        with self.assertRaises(RuntimeError):guard.prepare(self.package,self.root)
        self.stop.assert_not_called()

    def test_backend_edit_changes_build_even_if_app_identical(self):
        before=guard.build_info(self.package)
        (self.package/'start.py').write_text('changed backend')
        after=guard.build_info(self.package)
        self.assertNotEqual(before['build'],after['build']);self.assertEqual(before['app'],after['app'])

    def test_saved_configuration_step_is_not_running_work(self):
        self.assertFalse(guard.busy({**self.channel,'draftStep':3}))

    def test_deleted_channel_snapshot_is_not_scheduled_work(self):
        folder=self.root/'deleted';folder.mkdir()
        path=folder/'state.json'
        data=json.dumps({'id':'deleted','deletedAt':1,'active':False,'tasks':[{'editor':{'job':'old'}}]})
        path.write_text(data)
        guard.assert_idle(self.root)
        self.assertEqual(path.read_text(),data)

    def test_startup_tracks_the_venv_child_and_keeps_browser_preference(self):
        child=Mock(pid=900)
        child.poll.return_value=None
        child.wait.return_value=0
        self.listen.side_effect=lambda:{**self.proc,'pid':901,'parent':900}
        for open_browser in (True,False):
            with self.subTest(open_browser=open_browser),patch.object(guard,'launch_lock',return_value=nullcontext()),patch.object(guard,'prepare',return_value=False),patch.object(guard.subprocess,'Popen',return_value=child) as spawn:
                self.assertEqual(guard.main(open_browser=open_browser),0)
                args=spawn.call_args.args[0]
                self.assertEqual('--open' in args,open_browser)
                self.assertIn('--require-current',args)

    def test_command_must_identify_python_program_and_not_guide(self):
        self.assertTrue(guard.trusted_process(self.proc))
        self.assertTrue(guard.trusted_process({**self.proc,'command':'python launch.py --open'}))
        for command in ('python other.py','python start.py --guide','python -c "start.py"',
                        'python -c "print(1) start.py --open"','python -m http.server start.py'):
            self.assertFalse(guard.trusted_process({**self.proc,'command':command}))

if __name__=='__main__':unittest.main()
