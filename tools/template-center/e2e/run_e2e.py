"""ทดสอบซิงก์คลัง Template ครบสามโปรแกรม (ฉากทดสอบใน docs/template-center/CLAUDE-HANDOFF.md)

    py -3 tools/template-center/e2e/run_e2e.py [--keep]

เปิดระบบทดสอบในเครื่อง (server/scripts/template-center-sandbox.ts — ฐานข้อมูลแยก ไม่แตะ production)
→ Agent ใช้ CLI จริง (tc) สร้างร่างจากภาพเดียว แก้ ตรวจ เผยแพร่ → แต่ละโปรแกรมซิงก์ด้วยโค้ดจริงของตัวเอง
→ ตรวจ id/revision ในข้อมูลที่ใช้เตรียมสื่อ, งานที่ตรึงแล้ว, เน็ตหลุด, ไฟล์เสีย, ถอดปลายทาง, ปิด, ย้อนรุ่น
ผลเขียนที่ docs/template-center/evidence/e2e-result.json (ไม่มี token/รหัสผ่าน)
ต้องมี ffmpeg (FFMPEG_PATH หรือ ffmpeg ใน PATH) และ interpreter ของแต่ละโปรแกรม (ดู INTERPRETERS)
"""
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
TOOLS = ROOT / "tools" / "template-center"
PROGRAMS = ROOT / "programs"
SERVER = ROOT / "server"
EXAMPLE = TOOLS / "examples" / "morning-kitchen.draft.json"
IMAGE = TOOLS / "fixtures" / "morning-kitchen-reference.jpg"
EVIDENCE = ROOT / "docs" / "template-center" / "evidence" / "e2e-result.json"
THAI, SHOPEE, ADS = "affiliate-link-post", "shopee-affiliate-auto", "shopee-to-facebook-ads-affiliate"
HOME = Path(os.environ.get("USERPROFILE", str(Path.home())))
INTERPRETERS = {
    THAI: os.environ.get("TC_PY_THAIMART") or str(HOME / ".cache/codex-runtimes/codex-primary-runtime/dependencies/python/python.exe"),
    SHOPEE: os.environ.get("TC_PY_SHOPEE") or str(PROGRAMS / SHOPEE / ".venv/Scripts/python.exe"),
    ADS: os.environ.get("TC_PY_ADS") or str(Path(os.environ.get("LOCALAPPDATA", "")) / "Programs/Python/Python313/python.exe"),
}
WIRED = [p for p in (THAI, SHOPEE, ADS) if (PROGRAMS / p / "template_center.py").is_file()]   # โปรแกรมที่ต่อคลังกลางแล้วใน branch นี้
NODE_TSX = SERVER / "node_modules" / "tsx" / "dist" / "cli.mjs"
DEVICE = "e2e0" * 16
STEPS = []


class Failed(Exception):
    pass


def check(cond, step, detail):
    STEPS.append({"step": step, "ok": bool(cond), "detail": detail})
    print(("PASS " if cond else "FAIL ") + step, flush=True)
    if not cond:
        raise Failed(f"{step}: {json.dumps(detail, ensure_ascii=False)[:600]}")


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Env:
    def __init__(self, keep):
        self.tmp = Path(tempfile.mkdtemp(prefix="tc-e2e-"))
        self.keep = keep
        self.port = free_port()
        self.url = f"http://127.0.0.1:{self.port}"
        self.dead = f"http://127.0.0.1:{free_port()}"     # พอร์ตที่ไม่มีใครฟัง = จำลองเน็ตหลุด
        self.sandbox = None
        self.info = None

    def start(self):
        env = dict(os.environ, FFMPEG_PATH=os.environ.get("FFMPEG_PATH") or shutil.which("ffmpeg") or "")
        env.pop("DATABASE_URL", None)
        log = open(self.tmp / "sandbox.log", "w", encoding="utf-8")
        self.sandbox = subprocess.Popen(["node", str(NODE_TSX), "scripts/template-center-sandbox.ts", "--dir", str(self.tmp / "sandbox"),
                                         "--port", str(self.port), "--device", DEVICE], cwd=SERVER, env=env, stdout=log, stderr=subprocess.STDOUT)
        for _ in range(120):
            if (self.tmp / "sandbox" / "sandbox.json").exists():
                try:
                    with socket.create_connection(("127.0.0.1", self.port), timeout=1):
                        break
                except OSError:
                    pass
            if self.sandbox.poll() is not None:
                raise Failed("sandbox ปิดเอง: " + (self.tmp / "sandbox.log").read_text(encoding="utf-8")[-800:])
            time.sleep(0.5)
        self.info = json.loads((self.tmp / "sandbox" / "sandbox.json").read_text(encoding="utf-8"))

    def stop(self):
        if self.sandbox and self.sandbox.poll() is None:
            self.sandbox.terminate()
            try:
                self.sandbox.wait(10)
            except subprocess.TimeoutExpired:
                self.sandbox.kill()
        if not self.keep:
            shutil.rmtree(self.tmp, ignore_errors=True)

    # ---- CLI ของ Agent
    def tc(self, *args, stdin=None, server=None, home="owner", expect=0):
        env = dict(os.environ, TC_HOME=str(self.tmp / f"tc-home-{home}"))
        env.pop("TC_TOKEN", None)
        env.pop("TC_SERVER", None)
        if server:
            env.update(TC_SERVER=server, TC_TOKEN=json.loads((self.tmp / f"tc-home-{home}" / "credentials.json").read_text())["token"])
        p = subprocess.run(["node", str(NODE_TSX), str(TOOLS / "cli.ts"), *args], cwd=ROOT, env=env, input=stdin,
                           capture_output=True, text=True, encoding="utf-8", timeout=180)
        try:
            body = json.loads(p.stdout)
        except ValueError:
            raise Failed(f"tc {args[0]} ไม่ได้ JSON: {p.stdout[:300]} {p.stderr[:300]}")
        if expect is not None and p.returncode != expect:
            raise Failed(f"tc {' '.join(args[:3])} exit {p.returncode} (คาด {expect}): {body.get('summary') or body}")
        return body

    # ---- โปรแกรมลูกค้า
    def probe(self, program, *args, server=None):
        env = dict(os.environ, TC_E2E_DATA=str(self.tmp / "data" / program), TC_E2E_TOKEN=self.info["customer"]["tokens"][program],
                   TC_E2E_DEVICE=DEVICE, TC_E2E_USER=str(self.info["customer"]["userId"]),
                   TRIPLE_TEMPLATE_CENTER_URL=server or self.url, PYTHONIOENCODING="utf-8", PYTHONUTF8="1",
                   SHOPEE_AUTO_NO_AI="1")
        p = subprocess.run([INTERPRETERS[program], str(TOOLS / "e2e" / "program_probe.py"), *args], cwd=PROGRAMS / program,
                           env=env, capture_output=True, text=True, encoding="utf-8", timeout=180)
        if p.returncode:
            raise Failed(f"probe {program} {args}: {p.stderr[-1200:]}")
        return json.loads(p.stdout.strip().splitlines()[-1])

    def sync_all(self, server=None):
        return {prog: self.probe(prog, "sync", server=server) for prog in WIRED}


def central(result, tid):
    return [i for i in result["items"] if i["centralId"] == tid]


def scenario(e):
    # 1) ล็อกอินผู้ดูแลในระบบทดสอบ (รหัสผ่านทาง stdin) และแยกสิทธิ์ร่าง/เผยแพร่
    admins = e.info["admins"]
    me = e.tc("login", "--server", e.url, "--email", admins["owner"]["email"], stdin=admins["owner"]["password"])
    check(me["canPublish"], "ผู้ดูแลล็อกอินด้วย CLI ได้ และเผยแพร่ได้", {"summary": me["summary"]})
    ed = e.tc("login", "--server", e.url, "--email", admins["editor"]["email"], stdin=admins["editor"]["password"], home="editor")
    check(not ed["canPublish"], "บัญชีที่สิทธิ์ร่างอย่างเดียวเผยแพร่ไม่ได้", {"summary": ed["summary"]})

    # 2) ร่างจากภาพเดียว — เน็ตหลุดระหว่างส่ง แล้วส่งซ้ำได้รายการเดิม
    draft_file = e.tmp / "morning-kitchen.draft.json"
    shutil.copyfile(EXAMPLE, draft_file)
    lost = e.tc("draft", str(draft_file), server=e.dead, expect=4)
    check(lost["code"] == "NETWORK", "เน็ตหลุดตอนส่งร่าง: รายงานตรง ๆ ไม่อ้างว่าอัปโหลดแล้ว", {"summary": lost["summary"]})
    d1 = e.tc("draft", str(draft_file), "--image", str(IMAGE))
    d1b = e.tc("draft", str(draft_file), "--image", str(IMAGE))
    tid = d1["templateId"]
    check(d1b["templateId"] == tid and d1b.get("replayed") and len(e.tc("list")["items"]) == 1,
          "ส่งร่างซ้ำด้วย requestId เดิมไม่เกิดรายการซ้ำ", {"templateId": tid, "revision": d1["revision"]})
    before = e.sync_all()
    check(all(not central(r, tid) for r in before.values()), "ร่างยังไม่เผยแพร่: ทุกโปรแกรมที่ต่อแล้วยังไม่เห็น",
          {p: len(central(r, tid)) for p, r in before.items()})

    # 3) เจ้าของยืนยันภาพ แล้วแก้เฉพาะสีฉากของ Ads
    e.tc("revise", "--template", tid, "--base", "1", "--set", "/previewCleared=true")
    r3 = e.tc("revise", "--template", tid, "--base", "2", "--set", f'/variants/{ADS}/palette=["#FFF8E7","#805133"]')
    check(r3["changes"] == {"shared": [], "programs": {ADS: [f"/variants/{ADS}/palette"]}} and r3["readyToPublish"],
          "แก้เฉพาะสีของ Ads: อีกสอง variant ไม่เปลี่ยน", {"revision": r3["revision"], "changes": r3["changes"], "summary": r3["summary"]})

    # 4) เผยแพร่หนึ่งครั้ง (ผู้ไม่มีสิทธิ์ถูกปฏิเสธ · ต้องยืนยัน --yes)
    review = e.tc("review", "--template", tid)
    pa = review["publishArgs"]
    denied = e.tc("publish", "--template", tid, "--revision", str(pa["revision"]), "--digest", pa["digest"], "--expected-live", "none", "--yes",
                  home="editor", expect=1)
    check(denied["code"] == "PUBLISH_FORBIDDEN", "ผู้ไม่มีสิทธิ์เผยแพร่ไม่ได้", {"summary": denied["summary"]})
    ask = e.tc("publish", "--template", tid, "--revision", str(pa["revision"]), "--digest", pa["digest"], "--expected-live", "none", expect=3)
    check(ask["needsConfirmation"], "ไม่มี --yes = แสดงผลกระทบและรอเจ้าของยืนยัน", {"summary": ask["summary"]})
    pub = e.tc("publish", "--template", tid, "--revision", str(pa["revision"]), "--digest", pa["digest"], "--expected-live", "none", "--yes")
    status = e.tc("status", "--template", tid)
    after = e.sync_all()
    seen = {p: central(r, tid) for p, r in after.items()}
    check(all(len(v) == 1 and v[0]["revision"] == 3 for v in seen.values()),
          "เผยแพร่ครั้งเดียว: id และ revision ตรงกันทุกโปรแกรมที่ต่อแล้ว",
          {"releaseId": pub["releaseId"], "server": status["programs"],
           "programs": {p: {"id": v[0]["id"], "revision": v[0]["revision"], "releaseId": after[p]["status"]["releaseId"]} for p, v in seen.items()}})

    # 5) id ใหม่ไปถึงข้อมูลที่ใช้เตรียมสื่อจริง + ตรึงงาน A ที่ revision 3
    for prog in WIRED:
        e.probe(prog, "pin", seen[prog][0]["id"], "jobA")
    prep = {prog: e.probe(prog, "prep", "jobA")["prep"] for prog in WIRED}
    example = json.loads(EXAMPLE.read_text(encoding="utf-8"))["variants"]
    check(example[THAI]["imagePrompt"] in prep[THAI]["creativeRequestTemplate"]["prompt"] and prep[THAI]["renderPromptHasTemplate"],
          "Thaimart: Prompt กลางอยู่ในคำขอเขียนบทและแผนสร้างภาพ", prep[THAI])
    if SHOPEE in WIRED:
        s = prep[SHOPEE]["enabledStyle"]
        check(all(s.get(k) == example[SHOPEE][k] for k in ("scene", "presenter", "motion", "hook", "videoPrompt")),
              "Shopee Auto: scene/presenter/motion/hook/videoPrompt อยู่ในคำขอวางบทจริง", prep[SHOPEE])
    if ADS in WIRED:
        a = prep[ADS]
        check(example[ADS]["directions"]["square"] in a["squarePrompt"] and example[ADS]["directions"]["carousel"] in a["carouselPrompt"]
              and a["caption"] == example[ADS]["captionPattern"], "Ads: คำแนะนำแต่ละรูปแบบอยู่ใน prompt ภาพ และแคปชันกลางใช้ได้", a)
    etag_again = e.probe(THAI, "sync")
    check(etag_again["sync"]["changed"] is False, "ซิงก์ซ้ำโดยไม่มีอะไรเปลี่ยน: ได้ 304 ไม่โหลดซ้ำ", etag_again["sync"])

    # 6) ออก revision ถัดไประหว่างที่งาน A ทำอยู่: งานเดิมคงเวอร์ชันเดิม งานใหม่ใช้เวอร์ชันใหม่
    r4 = e.tc("revise", "--template", tid, "--base", "3", "--set", f"/variants/{SHOPEE}/hook=เปิดด้วยปัญหาในครัวตอนเช้า",
              "--set", f"/variants/{THAI}/imagePrompt=จัดสินค้าบนเคาน์เตอร์ไม้ แสงเช้าจากซ้าย ฉบับสี่",
              "--set", f"/variants/{ADS}/description=ฉากครัวโทนครีมฉบับสี่")
    rv = e.tc("review", "--template", tid)["publishArgs"]
    e.tc("publish", "--template", tid, "--revision", str(rv["revision"]), "--digest", rv["digest"], "--expected-live", "3", "--yes")
    after4 = e.sync_all()
    for prog in WIRED:
        e.probe(prog, "pin", central(after4[prog], tid)[0]["id"], "jobB")
    old = {prog: e.probe(prog, "prep", "jobA")["prep"]["revision"] for prog in WIRED}
    new = {prog: e.probe(prog, "prep", "jobB")["prep"]["revision"] for prog in WIRED}
    check(set(old.values()) == {3} and set(new.values()) == {4}, "งานที่เริ่มแล้วคง revision 3 · งานใหม่ใช้ revision 4",
          {"jobA": old, "jobB": new, "revision": r4["revision"]})
    if SHOPEE in WIRED:
        hook_old = e.probe(SHOPEE, "prep", "jobA")["prep"]["enabledStyle"]["hook"]
        check(hook_old == example[SHOPEE]["hook"], "Shopee: retry งานเดิมยังได้ hook ฉบับเดิม", {"hook": hook_old})

    # 7) เน็ตหลุด: ใช้คลังเดิมต่อและบอกสาเหตุ
    offline = e.sync_all(server=e.dead)
    check(all(not r["sync"]["ok"] and central(r, tid) and central(r, tid)[0]["revision"] == 4 for r in offline.values()),
          "เน็ตหลุด: ทุกโปรแกรมที่ต่อแล้วใช้คลังเดิม (revision 4) ต่อ", {p: r["status"].get("reason") for p, r in offline.items()})

    # 8) ไฟล์เสียในเครื่อง: ซ่อมเองในรอบซิงก์ถัดไป
    assets = list((e.tmp / "data" / THAI / "template-catalog" / "tm").glob("acct-*/assets/*.jpg"))
    for f in assets:
        f.write_bytes(b"\xff\xd8\xff corrupted")
    repaired = e.probe(THAI, "sync")
    import hashlib
    check(repaired["sync"]["ok"] and assets and all(hashlib.sha256(f.read_bytes()).hexdigest().startswith(f.stem) for f in assets),
          "ไฟล์ภาพเสีย: ซิงก์ครั้งถัดไปโหลดใหม่และตรวจ checksum ผ่าน", {"files": len(assets)})

    # 9) ถอดปลายทางหนึ่งตัว (ปิดเฉพาะฝั่ง Ads)
    r5 = e.tc("revise", "--template", tid, "--base", "4", "--remove-target", ADS)
    rv = e.tc("review", "--template", tid)["publishArgs"]
    e.tc("publish", "--template", tid, "--revision", str(rv["revision"]), "--digest", rv["digest"], "--expected-live", "4", "--yes")
    after5 = e.sync_all()
    check(all(bool(central(after5[p], tid)) == (p != ADS) for p in WIRED),
          "ถอด Ads: Ads ไม่เห็นรายการ โปรแกรมอื่นยังเห็น", {p: [i["revision"] for i in central(r, tid)] for p, r in after5.items()})
    if ADS in WIRED:
        check(e.probe(ADS, "prep", "jobB")["prep"]["revision"] == 4, "งาน Ads ที่ตรึงแล้วยังใช้ของเดิมได้หลังถูกถอด", {"revision": r5["revision"]})

    # 10) ปิดรายการ แล้วย้อนรุ่น
    e.tc("disable", "--template", tid, "--expected-live", "5", "--yes")
    off = e.sync_all()
    check(all(not central(r, tid) for r in off.values()), "ปิดรายการ: หายจากทุกโปรแกรมที่ต่อแล้วหลังซิงก์", {p: r["status"]["releaseId"] for p, r in off.items()})
    check(e.probe(THAI, "prep", "jobB")["prep"]["revision"] == 4, "ปิดแล้วงานที่ตรึงไว้ยังเตรียมสื่อได้", {})
    e.tc("rollback", "--template", tid, "--revision", "4", "--expected-live", "5", "--yes")
    back = e.sync_all()
    check(all(central(r, tid) and central(r, tid)[0]["revision"] == 4 for r in back.values()),
          "ย้อนรุ่นไปฉบับ 4: กลับมาครบทุกโปรแกรมที่ต่อแล้ว", {p: central(r, tid)[0]["revision"] for p, r in back.items()})

    # 11) ฉากชุด 4 ภาพ (ข้อมูลรุ่น 2): โปรแกรมที่ยังไม่รู้จักฟิลด์นี้ต้องใช้คลังต่อได้
    scenes = ["หัวเตาและพื้นผิวระยะใกล้", "มือกำลังใช้สินค้าบนเคาน์เตอร์", "ครัวทั้งห้องพร้อมสินค้า"]
    e.tc("revise", "--template", tid, "--base", "5", "--set", f"/variants/{THAI}/albumScenes={json.dumps(scenes, ensure_ascii=False)}")
    review = e.tc("review", "--template", tid)
    rv = review["publishArgs"]
    e.tc("publish", "--template", tid, "--revision", str(rv["revision"]), "--digest", rv["digest"], "--expected-live", "4", "--yes")
    sent = {n: next(i for i in e.tc("catalog", "--program", THAI, "--schema", n)["items"] if i["id"] == tid)["payload"] for n in ("1", "2")}
    check("albumScenes" not in sent["1"] and sent["2"]["albumScenes"] == scenes and all(s in review["summary"] for s in scenes),
          "ฉากชุด 4 ภาพ: Server ส่งเฉพาะโปรแกรมที่ขอข้อมูลรุ่น 2 และเจ้าของเห็นในสรุป", sent)
    now = e.probe(THAI, "sync")
    check(now["sync"]["ok"] and central(now, tid)[0]["revision"] == 6, "ฉากชุด 4 ภาพ: Thaimart ใน branch นี้ซิงก์ได้ ไม่ทิ้งคลัง",
          {"sync": now["sync"], "revision": central(now, tid)[0]["revision"]})
    if (PROGRAMS / THAI / "album.py").is_file():
        e.probe(THAI, "pin", central(now, tid)[0]["id"], "jobAlbum")
        album = e.probe(THAI, "prep", "jobAlbum")["prep"]
        check(central(now, tid)[0]["albumScenes"] == scenes and album["coverIsSinglePlan"] and len(album["albumPrompts"]) == 4
              and all(json.dumps(s, ensure_ascii=False) in p for s, p in zip(scenes, album["albumPrompts"][1:])),
              "ฉากชุด 4 ภาพ: ฉากที่เขียนบน Server อยู่ใน prompt ภาพที่ 2-4 ของ Thaimart และปกใช้แผนเดียวกับภาพเดี่ยว",
              {"prompts": [p[:160] for p in album["albumPrompts"]]})

    # 12) ย้ายข้อมูลเดิมแบบ dry-run (ไม่ลบ ไม่รวม ไม่ส่งขึ้น Server)
    inv = e.tc("import-legacy")
    check(inv["dryRun"] and inv["total"] >= 1, "dry-run ย้ายของเดิม: สรุปจำนวนและรายการซ้ำ", {"summary": inv["summary"], "counts": inv["counts"]})


def main():
    keep = "--keep" in sys.argv
    for prog in WIRED:
        exe = INTERPRETERS[prog]
        if not Path(exe).exists():
            raise SystemExit(f"ไม่พบ interpreter ของ {prog}: {exe} (ตั้ง TC_PY_* ได้)")
    e = Env(keep)
    result = {"startedAt": time.strftime("%Y-%m-%d %H:%M:%S"), "environment": "local sandbox (PGlite + disk) — not production",
              "programs": WIRED, "notWired": [p for p in (THAI, SHOPEE, ADS) if p not in WIRED]}
    try:
        e.start()
        scenario(e)
        result["ok"] = True
    except Failed as exc:
        result.update(ok=False, error=str(exc))
    finally:
        e.stop()
        result["steps"] = STEPS
        EVIDENCE.parent.mkdir(parents=True, exist_ok=True)
        EVIDENCE.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    passed = sum(s["ok"] for s in STEPS)
    if result["notWired"]:
        print("ข้ามเพราะยังไม่ได้ต่อคลังกลาง: " + ", ".join(result["notWired"]))
    print(f"\n{passed}/{len(STEPS)} steps passed · evidence: {EVIDENCE}" + ("" if result["ok"] else f"\n{result['error']}"))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
