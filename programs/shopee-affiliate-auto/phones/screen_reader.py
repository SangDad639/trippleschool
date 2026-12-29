"""Triple Bot's one-shot window-list reader, for Shopee screens that never idle.

The bundled jar is the build from Triple-Bot 35bb2014 (app/tbtype/dist).
It reads XML and exits; it does not install an app or enable an accessibility service.
Only the dump command is exposed here. The keyboard continues to handle typing.
"""
import hashlib
from pathlib import Path
import re

from . import ui
from .input import PhoneGone

JAR = Path(__file__).with_name("tb-type.jar")
SHA256 = "93683c022aad4a5b79ada7ad01b401bdc9e718d7b4eeed992a61e900fae617a6"
REMOTE_JAR = "/data/local/tmp/tb-type.jar"
FRAMEWORK = "/system/framework/uiautomator.jar"
MAIN = "net.triplegen.tbtype.Main"


class Reader:
    def __init__(self, device):
        self.device = device
        self.ready = False
        self.framework = False

    def prepare(self):
        if self.ready:
            return True
        try:
            if hashlib.sha256(JAR.read_bytes()).hexdigest() != SHA256:
                return False
        except OSError:
            return False
        _, out, _ = self.device.shell(
            f"sha256sum {REMOTE_JAR} 2>/dev/null; "
            f"if [ -f {FRAMEWORK} ]; then echo TBUIA=1; else echo TBUIA=0; fi", timeout=15)
        self.framework = "TBUIA=1" in out
        if not any(line.split()[:1] == [SHA256] for line in out.splitlines()):
            rc, _, _ = self.device.run("push", str(JAR), REMOTE_JAR, timeout=30)
            if rc:
                return False
            _, out, _ = self.device.shell(f"sha256sum {REMOTE_JAR}", timeout=15)
            if not any(line.split()[:1] == [SHA256] for line in out.splitlines()):
                return False
        self.ready = True
        return True

    def read(self, remote, compressed=False):
        # remote is the runner's constant path, never supplied by UI or a product.
        if not re.fullmatch(r"/sdcard/[a-z_]+\.xml", remote):
            raise ValueError("invalid screen dump path")
        try:
            if not self.prepare():
                return []
            cp = REMOTE_JAR + (":" + FRAMEWORK if self.framework else "")
            _, out, err = self.device.shell(
                f"CLASSPATH={cp} app_process /system/bin {MAIN} dump --out {remote} "
                f"--compressed {'true' if compressed else 'false'} --timeout-ms 3000", timeout=23)
            if not re.search(r"TBTYPE OK\b[^\r\n]*\bdumped=", out + "\n" + err):
                return []
            _, xml, _ = self.device.shell(f"cat {remote}", timeout=15)
            return ui.parse_nodes(xml)
        except PhoneGone:
            raise
        except Exception:
            return []
