"""What must and must not be in a sold package, checked on names, imports and page links. Development only.

tools/package.py stops the build on any of these. The list of shipped files is made by leaving things out, so
a new file ships by itself; these checks catch the other direction: a file left out that the program needs,
and a file kept in that belongs to the developer or to a person.
"""
import ast
from pathlib import Path, PurePosixPath
import posixpath
import re
import sys

# Never in a package, compared in lower case: folders at the top, folders anywhere, file names anywhere.
PRIVATE_TOP = {"data", "build", "dist", "design"}      # a nested "data" folder may be program code
PRIVATE_PARTS = {"dev-data", ".test-data", ".venv", ".deps", ".git", "__pycache__", "profile", "profiles",
                 "user data", "tests", "test", "node_modules"}
PRIVATE_NAMES = re.compile(r"(?i)^(test_.*\.py|.*_test\.py|\.env.*|.*\.env|.*\.local\..*|"
                           r"cookies(-journal|.*\.json)?|login data|"
                           r"web data|local state|.*\.(sqlite|db|pem|key|p12|pfx|log|pyc)|app\.lock|"
                           r"account\.json|device\.json|repair\.json|codex-thread.*)$")
# Customers read these. Every other document at the top, in docs/ or under tools/ is the developer's.
CUSTOMER_DOCS = {"AGENTS.md", "CHANGELOG.md", "docs/INSTALL-TH.md", "docs/USER-GUIDE-TH.md", "docs/PHONE-TH.md",
                 "docs/TROUBLESHOOTING-TH.md", "docs/THIRD-PARTY.md"}
CUSTOMER_TOOLS = {"tools/__init__.py", "tools/adb_bundle.py"}

# What an import may name besides our own files: Python itself, the packages in requirements.txt (test_install.py
# compares the two), and two names of the shared chat kit: a stub feedback_service.py makes, and MV Studio's job queue.
OUTSIDE = set(sys.stdlib_module_names) | {"httpx", "PIL", "playwright", "cloud", "flow"}
KIT = "feedback_original/"       # its files import each other by bare name (feedback_service.py loads them by path)

PAGES = {".html", ".js", ".css"}
_ASSET = re.compile(r"""["'(/`](assets/[A-Za-z0-9_.-]+\.[A-Za-z0-9]{2,5})""")
_CSS_URL = re.compile(r"""url\(\s*["']?(?!data:|https?:|#)([^"')?#]+)""")


def private_problems(names):
    """Names that belong to a person or a developer. Works on a folder, a zip or an installer's file list."""
    problems = []
    for name in sorted(names):
        path = PurePosixPath(name)
        parts = {p.lower() for p in path.parts[:-1]}
        if parts & PRIVATE_PARTS or path.parts[0].lower() in PRIVATE_TOP:
            problems.append(f"{name}: โฟลเดอร์นี้ห้ามอยู่ในชุดขาย")
        elif PRIVATE_NAMES.match(path.name):
            problems.append(f"{name}: ไฟล์ทดสอบหรือข้อมูลส่วนตัว ห้ามอยู่ในชุดขาย")
        elif developer_only(name):
            problems.append(f"{name}: เอกสารหรือเครื่องมือของผู้พัฒนา ห้ามอยู่ในชุดขาย")
    return problems


def developer_only(name):
    """A developer's document or tool. Documents at the top follow one rule: a name in CAPITALS is ours."""
    path = PurePosixPath(name)
    if name in CUSTOMER_DOCS or name in CUSTOMER_TOOLS:
        return False
    top = path.parts[0]
    return top == "tools" or top == "docs" or (len(path.parts) == 1 and path.suffix == ".md" and path.stem[:2].isupper())


def _modules(rel, tree):
    """Dotted names ``rel`` imports, relative ones made absolute. ``from a import b`` also yields a.b."""
    package = list(PurePosixPath(rel).parts[:-1])
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            yield from (a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom):
            base = package[:len(package) - node.level + 1] if node.level else []
            base = ".".join(base + ([node.module] if node.module else []))
            if base:
                yield base
            yield from (f"{base}.{a.name}" if base else a.name for a in node.names)


def _file_of(app, dotted):
    """The program file behind a dotted name, or None when it is not one of ours."""
    path = dotted.replace(".", "/")
    return next((f for f in (f"{path}.py", f"{path}/__init__.py") if (Path(app) / f).is_file()), None)


def _named(rel, tree):
    """The modules ``rel`` names outright: these must exist. In ``from a import b`` that is a; b may be a function."""
    package = list(PurePosixPath(rel).parts[:-1])
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            yield from (a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom):
            base = package[:len(package) - node.level + 1] if node.level else []
            yield ".".join(base + ([node.module] if node.module else []))


def _is_there(rel, dotted, files):
    if not dotted or dotted.split(".")[0] in OUTSIDE:
        return True
    path = dotted.replace(".", "/")
    return (f"{path}.py" in files or any(name.startswith(path + "/") for name in files)
            or rel.startswith(KIT) and f"{KIT}{path}.py" in files)


def import_problems(files, app):
    """A module a shipped file imports that the package leaves out, or that is not there at all."""
    problems = set()
    for rel, source in files.items():
        if not rel.endswith(".py"):
            continue
        try:
            tree = ast.parse(Path(source).read_text(encoding="utf-8-sig"))
        except (SyntaxError, ValueError) as exc:
            problems.add(f"{rel}: อ่านโค้ดไม่ได้ · {exc}")
            continue
        for dotted in _modules(rel, tree):
            needed = _file_of(app, dotted)
            if needed and needed not in files:
                problems.add(f"{rel}: ใช้ {needed} แต่ไฟล์นี้ไม่อยู่ในชุดขาย")
        problems |= {f"{rel}: import {dotted} แต่ไม่มีโมดูลนี้ในชุดขายหรือใน requirements.txt" for dotted in _named(rel, tree)
                     if not _is_there(rel, dotted, files) and not _file_of(app, dotted)}
    return sorted(problems)


def asset_problems(files):
    """A file under assets/ that a shipped page, script or stylesheet names but the package does not have."""
    problems = set()
    for rel, source in files.items():
        if PurePosixPath(rel).suffix.lower() not in PAGES:
            continue
        text = Path(source).read_text(encoding="utf-8-sig", errors="replace")
        wanted = set(_ASSET.findall(text))
        if rel.endswith(".css"):
            here = posixpath.dirname(rel)
            wanted |= {posixpath.normpath(posixpath.join(here, u.strip())) for u in _CSS_URL.findall(text)
                       if not u.startswith("/")}
        problems |= {f"{rel}: ใช้ {name} แต่ไม่มีไฟล์นี้ในชุดขาย" for name in wanted if name not in files}
    return sorted(problems)


def runtime_problems(files, app):
    return import_problems(files, app) + asset_problems(files)
