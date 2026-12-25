"""Observe only service tabs in the app's isolated Chrome profile."""
import json
from pathlib import Path
import subprocess
import socket
import time
from urllib.request import build_opener, ProxyHandler

def probe(port,expected=None):
    try:
        if type(port) is not int or not 0<port<65536:return None
        address="http://127.0.0.1:"+str(port)
        with build_opener(ProxyHandler({})).open(address+"/json/version",timeout=.7) as response:
            data=json.load(response)
        browser=data["webSocketDebuggerUrl"]
        if browser.startswith("ws://127.0.0.1:"+str(port)+"/devtools/browser/") and (not expected or expected==browser):
            return address,browser
    except (OSError,ValueError,KeyError,IndexError):pass
    return None

def endpoint(folder):
    for name in ("affiliate-cdp.json","studio-browser.json"):
        try:
            saved=json.loads((Path(folder)/name).read_text("utf-8-sig"))
            if not saved.get("browser"):continue
            live=probe(saved["port"],saved["browser"])
            if live:return live[0]
        except (OSError,ValueError,KeyError,TypeError):continue
    return None

def open_login(chrome,folder,url,cancel=None):
    folder=Path(folder).resolve()
    folder.mkdir(parents=True,exist_ok=True)
    live=endpoint(folder)
    if live:return live
    with socket.socket() as listener:
        listener.bind(("127.0.0.1",0))
        port=listener.getsockname()[1]
    process=subprocess.Popen([chrome,"--user-data-dir="+str(folder),"--no-first-run",
        "--no-default-browser-check","--disable-background-mode","--remote-debugging-address=127.0.0.1",
        "--remote-debugging-port="+str(port),"--new-window",url])
    deadline=time.monotonic()+20
    while time.monotonic()<deadline:
        if cancel and cancel.is_set():raise InterruptedError()
        live=probe(port)
        if live:
            (folder/"affiliate-cdp.json").write_text(json.dumps({"port":port,"browser":live[1]}),encoding="utf8")
            return live[0]
        if process.poll() is not None:
            # Existing pre-update Chrome retains ownership of this profile.
            raise RuntimeError("Chrome ของบัญชีนี้ยังใช้การเชื่อมต่อรุ่นเดิม ปิดหน้าต่างบัญชีนี้หนึ่งครั้ง แล้วกดเข้าสู่ระบบอีกครั้ง")
        time.sleep(.3)
    raise RuntimeError("เปิด Chrome ไม่สำเร็จ กรุณาลองเข้าสู่ระบบอีกครั้ง")
