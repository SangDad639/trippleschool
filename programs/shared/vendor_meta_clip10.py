"""คัดลอก programs/shared/meta_clip10/ (วิดีโอ 10 วิ) ไปไว้ในโปรแกรมทั้งสาม

    py -3 programs/shared/vendor_meta_clip10.py          คัดลอก + เขียน SOURCE.json
    py -3 programs/shared/vendor_meta_clip10.py --check  ตรวจว่าทุกสำเนาตรงต้นฉบับ (exit 1 ถ้าไม่ตรง)

แก้โค้ดที่ต้นฉบับ (shared) เท่านั้น แล้วรันคำสั่งนี้ — build ของแต่ละโปรแกรมตรวจ SOURCE.json ซ้ำ
"""
import hashlib
import json
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SOURCE = HERE / "meta_clip10"
PROGRAMS = ("affiliate-link-post", "shopee-affiliate-auto", "shopee-to-facebook-ads-affiliate")
SUFFIXES = {".py", ".js", ".css", ".ttf", ".txt"}


def files(folder):
    return sorted((p for p in folder.rglob("*") if p.is_file() and p.suffix in SUFFIXES
                   and "__pycache__" not in p.parts), key=lambda p: p.relative_to(folder).as_posix())


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def hashes(folder):
    return {p.relative_to(folder).as_posix(): digest(p) for p in files(folder)}


def manifest():
    version = next(line.split('"')[1] for line in (SOURCE / "__init__.py").read_text(encoding="utf-8").splitlines()
                   if line.startswith("VERSION"))
    return {"package": "meta_clip10", "version": version, "files": hashes(SOURCE)}


def check_copy(target):
    source = target / "SOURCE.json"
    current = json.loads(source.read_text(encoding="utf-8")) if source.is_file() else None
    want = manifest()
    problems = []
    if current != want:
        problems.append("SOURCE.json ไม่ตรงต้นฉบับ")
    have = hashes(target) if target.is_dir() else {}
    if have != want["files"]:
        problems.append(f"ไฟล์ไม่ตรง: {sorted(name for name, _ in set(have.items()) ^ set(want['files'].items()))}")
    return problems


def main():
    check = "--check" in sys.argv
    bad = False
    for name in PROGRAMS:
        target = HERE.parent / name / "meta_clip10"
        if check:
            problems = check_copy(target)
            print(f"{name}: {'ok' if not problems else '; '.join(problems)}")
            bad |= bool(problems)
            continue
        if target.exists():
            shutil.rmtree(target)
        for path in files(SOURCE):
            out = target / path.relative_to(SOURCE)
            out.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, out)
        (target / "SOURCE.json").write_text(json.dumps(manifest(), indent=1) + "\n", encoding="utf-8", newline="\n")
        print(f"{name}: copied {len(files(SOURCE))} files")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
