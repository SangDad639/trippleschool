"""Local HTTP service and background scheduler."""
import argparse
import json
import os
from pathlib import Path
import re
import secrets
import socket
import threading
import sys
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit, unquote, parse_qs
import webbrowser
from engine import Engine
from folder_lock import FolderInUse, lock_folder
from providers import Provider
import template_center
import updater
from shared_accounts import import_connections

APP=Path(__file__).resolve().parent
sys.path.insert(0,str(APP/".deps"))
from desktop_auth import DesktopAccount, CHECK_SECONDS

UPDATE_FIRST_CHECK=60  # seconds after opening
UPDATE_CHECK_EVERY=6*3600
UPDATE_BUSY="รอขั้นตอนที่กำลังทำอยู่ให้จบก่อน แล้วกดอัปเดตอีกครั้ง"

class Server(ThreadingHTTPServer):
    daemon_threads=True
    allow_reuse_address=False  # on Windows the default lets a second copy share the port
    request_queue_size=64  # default 5: Windows refuses the rest while busy, and the page never finishes loading
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        self.login_status={}
        self.login_cancel={}
        self.feedback_lock=threading.Lock()
        self.feedback=None
        self.update_info=None  # a newer release from Triple School, see updater.py
        self.update_lock=threading.Lock()
        self.start_args=sys.argv[1:]  # the restarted copy opens the same way
    def check_update(self):
        if not updater.updates_enabled():return None
        current=updater.current_version()
        info=updater.check(self.account.token(),self.account.device,current)
        self.update_info=info if info and updater.is_newer(info["latest"],current) else None
        return self.update_info
    def update_busy(self):
        with self.engine.lock:return bool(self.engine.busy or self.login_status)
    def update_status(self,result=None):
        info=self.update_info or {}
        return dict(current=updater.current_version(),latest=info.get("latest"),
                    notes=str(info.get("notes") or "")[:2000],busy=self.update_busy(),
                    enabled=updater.updates_enabled(),result=result)
    def install_update(self):
        """Download and stage the release while still running, then hand over to updater.py and close."""
        info=self.update_info
        if not updater.updates_enabled() or not info:raise updater.UpdateError("ไม่มีรุ่นใหม่ให้อัปเดต")
        if self.update_busy():raise updater.UpdateError(UPDATE_BUSY)
        updater.prepare(info)
        with self.engine.lock:
            if self.engine.busy or self.login_status:raise updater.UpdateError(UPDATE_BUSY)
            self.engine.paused=True  # no new step starts from here on
        try:updater.hand_over(info["latest"],self.start_args)
        except OSError:
            self.engine.paused=False
            raise updater.UpdateError("เปิดตัวอัปเดตไม่ได้") from None
        return info["latest"]
    def check_shared(self):
        def inspect_accounts():
            for account in self.engine.snapshot()["accounts"]:
                if not self.account.allowed():break
                if not account.get("sharedProfile"):continue
                key=account["id"]
                profile="profile:"+str(Path(account["sharedProfile"]).resolve()).lower()
                with self.engine.lock:
                    if key in self.engine.busy or profile in self.engine.busy:continue
                    cancellation=threading.Event()
                    self.login_cancel[key]=cancellation
                    self.login_status[key]="checking"
                    self.engine.busy.update({key,profile})
                def progress(status):
                    with self.engine.lock:
                        if not cancellation.is_set():self.login_status[key]=status
                try:self.engine.provider.connect(account,progress,cancellation)
                finally:
                    with self.engine.lock:
                        self.login_status.pop(key,None)
                        self.login_cancel.pop(key,None)
                        self.engine.busy.difference_update({key,profile})
        threading.Thread(target=inspect_accounts,daemon=True).start()
class Handler(SimpleHTTPRequestHandler):
    page_file=False
    def __init__(self,*args,**kwargs):
        super().__init__(*args,directory=str(APP),**kwargs)
    def log_message(self,*args):
        pass
    def end_headers(self):
        self.send_header("X-Frame-Options","DENY")  # no other site may frame the buttons
        if self.page_file:self.send_header("Cache-Control","no-store")  # an update must not run with the previous page files
        super().end_headers()
    def reply(self,value,status=200):
        raw=json.dumps(value,ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type","application/json; charset=utf-8")
        self.send_header("Content-Length",str(len(raw)))
        self.send_header("Cache-Control","no-store")
        self.send_header("X-Content-Type-Options","nosniff")
        self.end_headers()
        self.wfile.write(raw)
    def valid_host(self):
        return self.headers.get("Host") in {f"127.0.0.1:{self.server.server_port}",f"localhost:{self.server.server_port}"}
    def do_HEAD(self):
        self.send_error(405)
    def account_required(self):
        self.reply({"error":"เข้าสู่ระบบและตรวจสิทธิ์ Thaimart Affiliate Auto ก่อนใช้งาน","code":"ACCOUNT_REQUIRED"},401)
    def do_GET(self):
        if not self.valid_host():return self.reply({"error":"Host denied"},403)
        path=urlsplit(self.path).path
        if path=="/api/account":
            return self.reply(dict(self.server.account.public(),token=self.server.token))
        if path=="/api/feedback" or path.startswith(("/api/feedback/","/library/uploads/")):
            import feedback_host
            return feedback_host.get(self,path)
        if path=="/oauth/google/callback":
            try:
                self.server.account.finish_google(parse_qs(urlsplit(self.path).query))
                message,status="เข้าสู่ระบบแล้ว กลับไปที่ Thaimart Affiliate Auto ได้เลย",200
            except (ValueError,OSError):
                message,status="เข้าสู่ระบบไม่สำเร็จ กรุณากลับไปลองอีกครั้งใน Thaimart Affiliate Auto",400
            self.send_response(status)
            self.send_header("Content-Type","text/plain; charset=utf-8")
            self.send_header("Cache-Control","no-store")
            self.send_header("Referrer-Policy","no-referrer")
            self.end_headers()
            self.wfile.write(message.encode())
            return
        if path.startswith(("/api/","/media/","/template-center/")) and not self.server.account.allowed():
            return self.account_required()
        example=re.fullmatch(r"/template-center/video/(tpl_[a-f0-9]{12})\.mp4",path)
        if example:
            try:raw=self.server.engine.provider.center.video_example(example[1])
            except (OSError,ValueError,template_center.SyncError):raw=None
            if not raw:return self.reply({"error":"ไม่พบวิดีโอตัวอย่าง"},404)
            self.send_response(200)
            self.send_header("Content-Type","video/mp4")
            self.send_header("Content-Length",str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
            return
        if path.startswith("/template-center/preview/"):
            file=template_center.preview_file(self.server.engine.provider.center,path)
            if not file:return self.reply({"error":"Not found"},404)
            raw=file.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type","image/jpeg")
            self.send_header("Content-Length",str(len(raw)))
            self.send_header("Cache-Control","private, max-age=300")
            self.end_headers()
            self.wfile.write(raw)
            return
        if path=="/api/state":
            with self.server.engine.lock:
                state=self.server.engine.snapshot()
                state["runtimeMode"]="settings" if getattr(self.server,"ui_only",False) else "running"
                for row in state["rows"]:
                    row["waitingForRun"]=self.server.engine.waiting_for_run(row["id"])
                    row["scheduleWaitingForRun"]=(self.server.engine.wait_for_run
                                                 and row["id"] not in self.server.engine.started_rows)
                for a in state["accounts"]:
                    a["progress"]=self.server.login_status.get(a["id"])
                for task in state["tasks"]:
                    if task.get("image") and not task.get("renderedAt") and re.fullmatch(r"[a-f0-9]{32}",task["id"]):
                        try:task["renderedAt"]=(self.server.engine.root/"tasks"/task["id"]/"image.png").stat().st_mtime
                        except OSError:pass
            return self.reply(dict(state=state,token=self.server.token))
        if path=="/api/catalog":
            return self.reply(self.server.engine.provider.catalog())
        if path=="/api/update":
            return self.reply(self.server.update_status(updater.read_result()))
        if path=="/api/product-preview":
            row_id=parse_qs(urlsplit(self.path).query).get("row",[""])[0]
            task_id=parse_qs(urlsplit(self.path).query).get("task",[""])[0]
            state=self.server.engine.snapshot()
            if not any(r["id"]==row_id for r in state["rows"]):
                return self.reply({"error":"ไม่พบ Row"},404)
            files=[]
            for task in state["tasks"]:
                if task_id and task["id"]!=task_id:continue
                if task["row"]!=row_id or not re.fullmatch(r"[a-f0-9]{32}",task["id"]):continue
                file=self.server.engine.root/"tasks"/task["id"]/"product-preview.json"
                try:
                    files.append((file.stat().st_mtime_ns,file))
                except OSError:
                    continue
            for _,file in sorted(files,reverse=True):
                try:
                    if file.stat().st_size>2*1024*1024:raise ValueError("ข้อมูลผลค้นหาใหญ่เกินไป")
                    preview=json.loads(file.read_text(encoding="utf-8-sig"))
                    return self.reply(preview)
                except (OSError,ValueError):
                    continue
            return self.reply({"items":[],"updatedAt":None,"message":"ผลคัดสินค้าจะปรากฏเมื่อระบบค้นหาครั้งแรก"})
        if path.startswith("/media/"):
            if not re.fullmatch(r"/media/[a-f0-9]{32}/(?:(?:shot-[2-4]/)?image\.png|clip\.mp4|video-poster\.png)",path):
                return self.reply({"error":"Not found"},404)
            file=(self.server.engine.root/"tasks").joinpath(*path.split("/")[2:])
            if not file.is_file():return self.reply({"error":"Not found"},404)
            raw=file.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type","video/mp4" if path.endswith(".mp4") else "image/png")
            self.send_header("Content-Length",str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
            return
        if path not in {"/","/index.html","/app.js","/style.css"} and not re.fullmatch(r"/assets/[A-Za-z0-9_.-]+",path):
            return self.reply({"error":"Not found"},404)
        self.page_file=True
        return super().do_GET()
    def do_POST(self):
        if not self.valid_host() or self.headers.get("X-App-Token")!=self.server.token:
            return self.reply({"error":"Request denied"},403)
        path=urlsplit(self.path).path
        if path=="/api/feedback" or path.startswith("/api/feedback/"):
            import feedback_host
            return feedback_host.post(self,path)
        if path in {"/api/update/check","/api/update/apply"}:
            if not self.server.account.allowed():return self.account_required()
            return self.update_post(path)
        account_action=re.fullmatch(r"/api/account/(login|recheck|google|logout)",path)
        if not account_action and path!="/api/action":return self.reply({"error":"Not found"},404)
        if not account_action and not self.server.account.allowed():return self.account_required()
        try:
            size=int(self.headers.get("Content-Length","0"))
            if not 0<size<250000:raise ValueError("ข้อมูลใหญ่เกินไป")
            p=json.loads(self.rfile.read(size))
            if not isinstance(p,dict):raise ValueError("ข้อมูลไม่ถูกต้อง")
            if account_action:
                try:return self.reply(self.server.account.action(account_action[1],p))
                except OSError:return self.reply({"error":"บันทึกข้อมูลบัญชีไม่ได้"},500)
            if getattr(self.server,"ui_only",False) and p["action"] in {"run","test","resume","retryRules","connect","reloadPages","importAccounts"}:
                raise ValueError("ขณะนี้เปิดเฉพาะหน้าตั้งค่า คิวงานยังไม่เริ่มทำงาน")
            if p["action"] in {"run","test","resume","retryRules"} and not self.server.account.check()["allowed"]:
                return self.account_required()
            if p["action"]=="importAccounts":
                result=import_connections(self.server.engine)
                self.server.check_shared()
                return self.reply(result)
            if p["action"]=="syncCatalog":
                return self.reply(self.server.engine.provider.sync_catalog())
            if p["action"]=="deleteAccount":
                key=p.get("id")
                with self.server.engine.lock:
                    if key in self.server.engine.busy and key not in self.server.login_cancel:
                        raise ValueError("บัญชีนี้กำลังทำงาน กรุณารอขั้นตอนปัจจุบันจบ")
                    result=self.server.engine.action(p)
                    cancellation=self.server.login_cancel.get(key)
                    if cancellation:cancellation.set()
                    self.server.login_status.pop(key,None)
                return self.reply(result)
            if p["action"] in {"connect","reloadPages"}:
                account=next((a for a in self.server.engine.snapshot()["accounts"] if a["id"]==p.get("id")),None)
                if not account:raise ValueError("ไม่พบบัญชี")
                if p["action"]=="reloadPages" and account["service"]!="fb":
                    raise ValueError("เลือกบัญชี Facebook ที่ต้องการโหลดเพจ")
                key=account["id"]
                resources={key}
                if account.get("sharedProfile"):
                    resources.add("profile:"+str(Path(account["sharedProfile"]).resolve()).lower())
                def progress(status):
                    with self.server.engine.lock:
                        if not cancellation.is_set():
                            self.server.login_status[key]=status
                with self.server.engine.lock:
                    if resources & self.server.engine.busy:
                        raise ValueError("บัญชีนี้กำลังทำงาน กรุณารอขั้นตอนปัจจุบันจบ")
                    cancellation=threading.Event()
                    self.server.login_cancel[key]=cancellation
                    self.server.engine.busy.update(resources)
                    progress("opening")
                def connect():
                    try:self.server.engine.provider.connect(account,progress,cancellation,interactive=p["action"]=="connect")
                    finally:
                        with self.server.engine.lock:
                            self.server.login_status.pop(key,None)
                            self.server.login_cancel.pop(key,None)
                            self.server.engine.busy.difference_update(resources)
                threading.Thread(target=connect,daemon=True).start()
                return self.reply({"ok":True})
            return self.reply(self.server.engine.action(p))
        except (ValueError,KeyError,TypeError,StopIteration) as exc:
            return self.reply({"error":str(exc)},400)

    def update_post(self,path):
        server=self.server
        if not server.update_lock.acquire(blocking=False):
            return self.reply({"error":"กำลังอัปเดตอยู่ รอสักครู่"},409)
        handed=False
        try:
            if path=="/api/update/check":
                server.check_update()
                return self.reply(server.update_status())
            version=server.install_update()
            handed=True
        except updater.UpdateError as exc:
            return self.reply({"error":str(exc)},409)
        except (ValueError,OSError) as exc:  # not signed in / disk
            return self.reply({"error":str(exc) or "อัปเดตไม่สำเร็จ"},502)
        finally:
            if not handed:server.update_lock.release()
        # Close even when the page has gone meanwhile (reloaded, timed out): updater.py is waiting.
        threading.Timer(0.5,server.shutdown).start()
        try:self.reply({"ok":True,"version":version})
        except OSError:pass

def page_url(port):
    """The version makes a new address after each update, so the browser cannot reuse the old page."""
    return f"http://127.0.0.1:{port}/?v="+(APP/"VERSION").read_text(encoding="utf-8").strip()

def show_running(port,open_browser):
    """A second double-click: bring up the copy that is already running."""
    url=f"http://127.0.0.1:{port}/"
    try:socket.create_connection(("127.0.0.1",port),timeout=3).close()
    except OSError:  # that copy is still finishing a step after closing, or uses another port
        raise SystemExit(f"มีโปรแกรมใช้ข้อมูลชุดนี้อยู่ แต่ไม่ได้เปิดหน้าที่ {url} "
                         "อาจกำลังจบขั้นตอนที่ค้าง รอสักครู่แล้วเปิดใหม่")
    if open_browser:webbrowser.open(page_url(port))
    # stderr: Thai text there cannot crash on a redirected non-Thai code page.
    print(f"Thaimart Affiliate Auto เปิดอยู่แล้ว {url}",file=sys.stderr,flush=True)

def claim(data,port):
    """Take the data folder, then the port. Saved work is read only after both succeed."""
    Path(data).mkdir(parents=True,exist_ok=True)
    data_lock=lock_folder(data)
    try:return data_lock,Server(("127.0.0.1",port),Handler)
    except OSError:
        os.close(data_lock)
        raise SystemExit(f"เปิดไม่ได้ พอร์ต {port} มีโปรแกรมอื่นใช้อยู่ ถ้า Thaimart Affiliate Auto "
                         "เปิดค้างไว้ตั้งแต่ก่อนอัปเดต ให้ปิดหน้าต่างเดิมแล้วเปิดใหม่")

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--port",type=int,default=8874)
    parser.add_argument("--no-browser",action="store_true")
    parser.add_argument("--ui-only",action="store_true",help="Serve settings and saved results without starting workers")
    parser.add_argument("--wait-for-run",action="store_true",help="Keep saved work idle until Run, Test or Resume is clicked")
    parser.add_argument("--data",default=str(APP/"data"))
    args=parser.parse_args()
    try:data_lock,server=claim(args.data,args.port)
    except FolderInUse:return show_running(args.port,not args.no_browser)
    server.ui_only=args.ui_only
    server.token=secrets.token_urlsafe(32)
    account=server.account=DesktopAccount(args.data,server.server_port)
    engine=Engine(args.data,wait_for_run=args.wait_for_run,allowed=account.allowed,data_lock=data_lock)
    engine.provider=Provider(engine)
    engine.provider.center.credentials=template_center.credentials(account)
    server.engine=engine
    def refresh_account():
        while not engine.closed.is_set():
            account.check()
            engine.closed.wait(CHECK_SECONDS)
    def services():
        started=False
        while not engine.closed.is_set():
            account.changed.clear()
            if account.allowed():
                if not started:
                    import_connections(engine)
                    server.check_shared()
                    threading.Thread(target=engine.loop,daemon=True).start()
                    started=True
                engine.provider.maintain_catalog()
            account.changed.wait(30)
    def watch_updates():
        if engine.closed.wait(UPDATE_FIRST_CHECK):return
        while not engine.closed.is_set():
            if account.allowed():
                try:server.check_update()
                except (updater.UpdateError,ValueError,OSError):pass  # offline: the button asks again
            engine.closed.wait(UPDATE_CHECK_EVERY)
    threading.Thread(target=refresh_account,daemon=True).start()
    if not args.ui_only:threading.Thread(target=services,daemon=True).start()
    threading.Thread(target=watch_updates,daemon=True).start()
    reopened=os.environ.pop("THAIMART_REOPEN",None)=="1"  # updater.py: the page reloads by itself
    if not args.no_browser and not reopened:webbrowser.open(page_url(args.port))
    print(f"Thaimart Affiliate Auto http://127.0.0.1:{args.port}/",flush=True)
    try:server.serve_forever()
    except KeyboardInterrupt:pass
    finally:
        server.server_close()
        if engine.busy:print("กำลังรอขั้นตอนที่ทำอยู่ให้จบ อย่าเพิ่งปิดหน้าต่างนี้",file=sys.stderr,flush=True)
        engine.close()
if __name__=="__main__":
    main()

