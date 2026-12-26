r"""Turn the packaged folder into the one file a customer double-clicks. Development only, never sold itself.

Inno Setup 6 (https://jrsoftware.org/isdl.php) makes it from tools/installer/setup.iss. Chosen over a bootstrapper of
our own: it handles shortcuts, the uninstall entry, Thai paths, upgrades and files in use, and antivirus programs
know it. It must be installed on the computer that builds, never on a customer's. SHOPEE_ISCC names another ISCC.exe.

The result is NOT signed: Windows SmartScreen shows a blue warning until it is (docs/INSTALL-TH.md tells customers
what to press). Signing needs a code-signing certificate in Triple School's name from a public authority; then sign
the .exe with signtool (SHA-256, with a timestamp) before publish.py makes its hash public.
"""
import os
from pathlib import Path
import re
import subprocess

HERE = Path(__file__).resolve().parent
SCRIPT = HERE / "installer" / "setup.iss"
PLACES = (r"%LOCALAPPDATA%\Programs\Inno Setup 6", r"%ProgramFiles(x86)%\Inno Setup 6", r"%ProgramFiles%\Inno Setup 6")
TIMEOUT = 900
_PACKED = re.compile(r"^\s+(?:Compressing|Storing):\s+(.+?)(?:\s{3}\(.*\))?\s*$", re.M)


class SetupError(RuntimeError):
    pass


def compiler():
    """ISCC.exe, or None."""
    found = [os.environ.get("SHOPEE_ISCC", "")] + [str(Path(os.path.expandvars(p)) / "ISCC.exe") for p in PLACES]
    return next((Path(p) for p in found if p and Path(p).is_file()), None)


def file_name(version, channel):
    """A test build says so in its name, so nobody hands it to a customer by mistake."""
    return f"ShopeeAffiliateAuto-Setup-{version}" + ("" if channel == "final" else f"-{channel}")


def packed(output, folder):
    """The files of ``folder`` that the compiler says it put into the installer, as relative paths."""
    root = str(Path(folder).resolve()).lower() + "\\"
    return {line[len(root):].replace("\\", "/") for line in _PACKED.findall(output) if line.lower().startswith(root)}


def build(folder, out, version, channel):
    """-> path of the installer. Raises SetupError when it cannot be made or does not hold exactly the package."""
    folder, out, tool = Path(folder).resolve(), Path(out).resolve(), compiler()
    if tool is None:
        raise SetupError("ไม่พบ Inno Setup 6 (ISCC.exe) ติดตั้งจาก https://jrsoftware.org/isdl.php หรือใช้ --no-setup")
    name = file_name(version, channel)
    done = subprocess.run([tool, f"/DFolder={folder}", f"/DVersion={version}", f"/DChannel={channel}", f"/O{out}",
                           f"/F{name}", SCRIPT], capture_output=True, stdin=subprocess.DEVNULL, timeout=TIMEOUT)
    output = done.stdout.decode("utf-8", "replace")
    if done.returncode:
        raise SetupError("Inno Setup: " + (done.stderr.decode("utf-8", "replace").strip() or output[-800:]))
    wanted = {p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file()}
    differ = wanted ^ packed(output, folder)
    if differ:
        raise SetupError("ไฟล์ในตัวติดตั้งไม่ตรงกับชุดขาย: " + ", ".join(sorted(differ)[:10]))
    return out / f"{name}.exe"
