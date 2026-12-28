"""install.command and "VDO ENG Post.command", really run by bash with macOS's programs replaced by small fakes."""
import os
import re
import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless

HERE = Path(__file__).resolve().parent
OPENER = "VDO ENG Post.command"


def find_bash():
    """Windows' own bash.exe is only a door to Linux, so take Git's."""
    git = shutil.which("git")
    beside_git = [Path(git).resolve().parents[n] / "bin/bash.exe" for n in (1, 2)] if git and os.name == "nt" else []
    found = next((str(p) for p in beside_git if p.is_file()), None)
    return found or (shutil.which("bash") if os.name != "nt" else None)


BASH = find_bash()
FAKES = {
    "uname": 'echo "${FAKE_SYSTEM:-Darwin}"',
    "sw_vers": 'echo "${FAKE_MACOS:-15.3.1}"',
    "sysctl": '[ "$FAKE_CHIP" = arm64 ] && echo 1 || exit 1',
    "curl": 'echo "curl $*" >> "$LOG"\n[ "$FAKE_OFFLINE" = 1 ] && exit 6\n'
            'while [ $# -gt 0 ]; do [ "$1" = -o ] && out="$2"; shift; done\necho archive > "$out"',
    "shasum": 'echo "${FAKE_SHA}  file"',
    "tar": 'while [ $# -gt 0 ]; do [ "$1" = -C ] && to="$2"; shift; done\n'
           'mkdir -p "$to/python/bin" && cp "$FAKE_PYTHON" "$to/python/bin/python3.13"',
}
# Stands in for both the downloaded Python and the one in .venv.
PYTHON = r'''#!/bin/bash
echo "python $*" >> "$LOG"
case "$*" in
  *"-m venv"*) mkdir -p .venv/bin && cp "$FAKE_PYTHON" .venv/bin/python && echo "(python 3.13)" > .venv/pip ;;
  *"-m pip --version"*) echo "pip 25.3 from .venv/lib $(cat .venv/pip)" ;;
  *"mac_setup.py --check"*) exit "${FAKE_CHECK:-0}" ;;
  *mac_setup.py*) exit "${FAKE_SETUP:-0}" ;;
  *"launch.py --update"*) exit "${FAKE_UPDATE:-0}" ;;
  *launch.py*) exit "${FAKE_LAUNCH:-0}" ;;
esac
'''


@skipUnless(BASH, "needs a real bash")
class Scripts(TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        self.home, self.app, self.fakes = root / "home of me", root / "vdo eng post", root / "fakes"
        for folder in (self.home, self.app, self.fakes):
            folder.mkdir()
        for name in ("install.command", OPENER):
            shutil.copy(HERE / name, self.app / name)
        for name, body in FAKES.items():
            self.script(self.fakes / name, "#!/bin/bash\n" + body + "\n")
        self.python = self.script(root / "fake-python", PYTHON)
        self.log = root / "log.txt"
        self.log.write_text("")
        text = (HERE / "install.command").read_text("utf8")
        self.apple, self.intel = (re.search(rf"SHA256_{name}=([0-9a-f]{{64}})", text)[1] for name in ("APPLE", "INTEL"))

    def script(self, path, text):
        path.write_bytes(text.encode("utf8"))
        path.chmod(0o755)
        return path

    def run_script(self, name, *args, **fake):
        env = {k: v for k, v in os.environ.items() if k not in ("CODEX_SANDBOX", "HOME", "PATH")}
        env.update(HOME=self.home.as_posix(), LOG=self.log.as_posix(), FAKE_PYTHON=self.python.as_posix(),
                   FAKE_CHIP="arm64", FAKE_SHA=self.apple, PATH=os.environ["PATH"])
        env.update(fake)
        # Git's bash puts its own programs first, so the fakes are put in front from inside.
        command = 'export PATH="$(cd "$1" && pwd):$PATH"; script="$2"; shift 2; bash "$script" "$@"'
        done = subprocess.run([BASH, "-c", command, "bash", self.fakes.as_posix(), (self.app / name).as_posix(), *args],
                              env=env, capture_output=True, stdin=subprocess.DEVNULL, timeout=60)
        return done.returncode, (done.stdout + done.stderr).decode("utf8", "replace")

    def logged(self):
        return self.log.read_text("utf8")

    def tools(self):
        return self.home / "Library/Application Support/TripleSchool/tools"

    def test_a_new_mac_gets_python_the_environment_and_the_rest(self):
        code, said = self.run_script("install.command", "--start-at-login")
        self.assertEqual(code, 0, said)
        self.assertIn("cpython-3.13.18%2B20261215-aarch64-apple-darwin-install_only_stripped.tar.gz", self.logged())
        self.assertIn("https://github.com/astral-sh/python-build-standalone/releases/download/20261215/", self.logged())
        self.assertTrue((self.tools() / "python-3.13.18/bin/python3.13").is_file())
        self.assertTrue((self.app / ".venv/bin/python").is_file())
        self.assertIn("mac_setup.py --start-at-login", self.logged())
        self.assertEqual([p.name for p in self.tools().iterdir()], ["python-3.13.18"])  # no download left behind

    def test_an_intel_mac_gets_the_intel_build(self):
        code, said = self.run_script("install.command", FAKE_CHIP="intel", FAKE_SHA=self.intel)
        self.assertEqual(code, 0, said)
        self.assertIn("-x86_64-apple-darwin-", self.logged())

    def test_installing_again_downloads_nothing(self):
        self.run_script("install.command")
        self.log.write_text("")
        code, said = self.run_script("install.command")
        self.assertEqual(code, 0, said)
        self.assertNotIn("curl", self.logged())
        self.assertIn("mac_setup.py", self.logged())

    def test_an_environment_cut_short_or_of_another_python_is_made_again(self):
        self.run_script("install.command")
        for left_behind in ("", "(python 3.12)"):  # pip goes in last, so a closed window leaves none
            with self.subTest(left_behind=left_behind):
                (self.app / ".venv/pip").write_text(left_behind)
                self.log.write_text("")
                code, said = self.run_script("install.command")
                self.assertEqual(code, 0, said)
                self.assertIn("-m venv --clear .venv", self.logged())
                self.assertNotIn("curl", self.logged())

    def test_a_changed_or_unfinished_download_is_never_used(self):
        for fake in ({"FAKE_SHA": self.intel}, {"FAKE_SHA": ""}, {"FAKE_OFFLINE": "1"}):
            with self.subTest(fake=fake):
                code, said = self.run_script("install.command", **fake)
                self.assertEqual(code, 1, said)
                self.assertFalse((self.tools() / "python-3.13.18").exists())
                self.assertFalse((self.app / ".venv").exists())
                self.assertNotIn("mac_setup.py", self.logged())
                self.assertEqual(list(self.tools().iterdir()), [])

    def test_an_old_macos_another_system_and_a_sandbox_change_nothing(self):
        too_old = [({"FAKE_MACOS": version}, 1) for version in ("10.15.7", "11.7", "12.7.6", "13.0", "13.4.1")]
        for fake, expected in (*too_old, ({"FAKE_SYSTEM": "Linux"}, 1), ({"CODEX_SANDBOX": "seatbelt"}, 3)):
            with self.subTest(fake=fake):
                code, said = self.run_script("install.command", **fake)
                self.assertEqual(code, expected, said)
        self.assertEqual(self.logged(), "")
        self.assertEqual(list(self.home.iterdir()), [])

    def test_every_macos_the_program_can_run_on_is_accepted(self):
        for version in ("13.5", "13.7.8", "14.0", "15.3.1", "26.1"):
            with self.subTest(version=version):
                code, said = self.run_script("install.command", FAKE_MACOS=version)
                self.assertEqual(code, 0, said)

    def test_the_opener_installs_first_then_opens(self):
        code, said = self.run_script(OPENER, "--no-browser")
        self.assertEqual(code, 0, said)
        steps = [line for line in self.logged().splitlines() if ".py" in line]
        self.assertEqual(steps, ["python -X utf8 mac_setup.py", "python -X utf8 launch.py --open --no-browser"])

    def test_an_installed_copy_is_updated_before_anything_of_it_is_checked(self):
        """The check loads the whole program: a release that cannot start would keep the next one out for good."""
        self.run_script("install.command")
        self.log.write_text("")
        self.assertEqual(self.run_script(OPENER, "--no-browser")[0], 0)
        self.assertEqual(self.logged().splitlines(), [
            "python -X utf8 launch.py --update", "python -X utf8 mac_setup.py --check",
            "python -X utf8 launch.py --open --no-update --no-browser"])

    def test_the_opener_stops_at_once_inside_an_ais_sandbox(self):
        self.run_script("install.command")
        self.log.write_text("")
        self.assertEqual(self.run_script(OPENER, FAKE_UPDATE="3")[0], 3)
        self.assertEqual(self.logged().splitlines(), ["python -X utf8 launch.py --update"])

    def test_missing_packages_are_installed_again_and_other_problems_stop_there(self):
        self.run_script("install.command")
        self.log.write_text("")
        self.assertEqual(self.run_script(OPENER, FAKE_CHECK="2")[0], 0)
        self.assertIn("launch.py --open", self.logged())
        for answer in ("1", "3"):
            self.log.write_text("")
            self.assertEqual(self.run_script(OPENER, FAKE_CHECK=answer)[0], int(answer))
            self.assertNotIn("launch.py --open", self.logged())

    def test_a_failed_start_is_not_reported_as_open(self):
        self.run_script("install.command")
        code, said = self.run_script(OPENER, FAKE_LAUNCH="1")
        self.assertEqual(code, 1)
        self.assertIn("ไม่สำเร็จ", said)
        self.assertNotIn("เปิดโปรแกรมแล้ว", said)
