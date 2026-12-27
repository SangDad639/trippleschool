"""คัดลอก programs/shared/template_catalog/ ไปไว้ในโปรแกรมทั้งสาม (เพื่อให้ตัวติดตั้งแต่ละตัวมี client ในตัว)

    py -3 programs/shared/vendor_template_catalog.py          คัดลอก + เขียน SOURCE.json
    py -3 programs/shared/vendor_template_catalog.py --check  ตรวจว่าทุกสำเนาตรงต้นฉบับ (exit 1 ถ้าไม่ตรง)

แก้โค้ดที่ต้นฉบับ (shared) เท่านั้น แล้วรันคำสั่งนี้ — เทสต์และ build ของแต่ละโปรแกรมตรวจ SOURCE.json ซ้ำ
"""
import hashlib
import json
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SOURCE = HERE / "template_catalog"
PROGRAMS = ("affiliate-link-post", "shopee-affiliate-auto", "shopee-to-facebook-ads-affiliate")


def wired(name):
    """โปรแกรมที่ต่อคลังกลางแล้วเท่านั้น — ไม่สร้างโฟลเดอร์ให้โปรแกรมที่ยังไม่อยู่ใน branch นี้"""
    return (HERE.parent / name / "template_center.py").is_file()


def files(folder):
    return sorted(p for p in folder.glob("*.py") if p.is_file())


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def manifest():
    from template_catalog import VERSION  # noqa: E402  (โหลดจากต้นฉบับ)
    return {"package": "template_catalog", "version": VERSION, "files": {p.name: digest(p) for p in files(SOURCE)}}


def check_copy(target):
    """คืนรายการปัญหาของสำเนาในโปรแกรมหนึ่งตัว (ว่าง = ตรงต้นฉบับ)"""
    src = json.loads((target / "SOURCE.json").read_text(encoding="utf-8")) if (target / "SOURCE.json").is_file() else None
    want = manifest()
    problems = []
    if src != want:
        problems.append("SOURCE.json ไม่ตรงต้นฉบับ")
    have = {p.name: digest(p) for p in files(target)} if target.is_dir() else {}
    if have != want["files"]:
        problems.append(f"ไฟล์ไม่ตรง: {sorted(set(have.items()) ^ set(want['files'].items()))}")
    return problems


def main():
    sys.path.insert(0, str(HERE))
    check = "--check" in sys.argv
    bad = False
    for name in filter(wired, PROGRAMS):
        target = HERE.parent / name / "template_catalog"
        if check:
            problems = check_copy(target)
            print(f"{name}: {'ok' if not problems else '; '.join(problems)}")
            bad |= bool(problems)
            continue
        if target.exists():
            shutil.rmtree(target)
        target.mkdir(parents=True)
        for p in files(SOURCE):
            shutil.copyfile(p, target / p.name)
        (target / "SOURCE.json").write_text(json.dumps(manifest(), indent=1) + "\n", encoding="utf-8", newline="\n")
        print(f"{name}: copied {len(files(SOURCE))} files")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
