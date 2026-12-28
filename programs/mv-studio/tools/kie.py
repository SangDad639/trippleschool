"""Minimal KIE.ai client: upload / create / wait / download.

Usage:
  py kie.py upload <local_file>                       -> prints public URL (24h)
  py kie.py run <request.json> <out_dir> [name]       -> create task, wait, download results
  py kie.py credit
"""
import http.client
import json
import mimetypes
import os
import pathlib
import socket
import ssl
import sys
import time
import urllib.error
import urllib.request
import uuid
import entitlement
import reviews
import statusio

ROOT = pathlib.Path(__file__).resolve().parent.parent
API = "https://api.kie.ai/api/v1"
UPLOAD = "https://kieai.redpandaai.co/api/file-stream-upload"
POLL_SECONDS = 10
TIMEOUT_SECONDS = 60 * 60


class Unsure(RuntimeError):
    """The paid request was sent but its answer never arrived: it may or may not have been billed."""


NEVER_SENT = (socket.gaierror, ConnectionRefusedError, ssl.SSLCertVerificationError)


def api_key():
    key = os.environ.get("KIE_API_KEY")
    if key:
        return key
    here = pathlib.Path.cwd().resolve()
    for d in (here, *here.parents, ROOT, *ROOT.parents):
        env = d / ".env"
        if env.is_file():
            for line in env.read_text(encoding="utf-8").splitlines():
                if line.startswith("KIE_API_KEY="):
                    return line.split("=", 1)[1].strip().strip('"')
    raise RuntimeError("KIE_API_KEY not found in env or any parent .env")


def check_review(body):
    """The project's review checkpoints that must be passed before this paid request."""
    here = pathlib.Path.cwd().resolve()
    project = next((d for d in (here, *here.parents) if (d / "job.json").is_file()), None)
    if project and (project / "status.json").is_file():
        st = statusio.read(project / "status.json")
        model = body.get("model", "")
        if model == "happywan/video":
            reviews.require(st, "video", include=True)
        elif model.startswith("ai-music-api/"):
            reviews.require(st, "song" if model.endswith("/generate") else "analyze")
        else:
            active = next((t["key"] for t in st.get("tasks", []) if t["state"] == "run"
                           and t["key"] in ("cast", "scenes", "props")), None)
            reviews.require(st, active or "cast")
            if "reviewSteps" in st and not active:
                raise reviews.Blocked("กรุณาเริ่มขั้นนักแสดง ฉาก หรือพร็อพ ก่อนสร้างภาพ")


def request(method, url, body=None, headers=None):
    if method == "POST" and url == f"{API}/jobs/createTask":  # the only request KIE bills
        if isinstance(body, dict):
            check_review(body)
        entitlement.require("create")
        lost = Unsure
    else:
        lost = RuntimeError
    hdrs = {"Authorization": f"Bearer {api_key()}", **(headers or {})}
    if isinstance(body, (dict, list)):
        body = json.dumps(body).encode()
        hdrs["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=body, method=method, headers=hdrs)
    try:
        with urllib.request.urlopen(req, timeout=300) as resp:
            return json.loads(resp.read())
    except urllib.error.HTTPError as err:  # raise, never sys.exit: callers in worker threads must survive
        kind = lost if err.code >= 500 else RuntimeError
        raise kind(f"HTTP {err.code} {url}: {err.read().decode(errors='replace')[:500]}") from None
    except (urllib.error.URLError, http.client.HTTPException, OSError, ValueError) as err:
        kind = RuntimeError if isinstance(getattr(err, "reason", err), NEVER_SENT) else lost
        raise kind(f"{method} {url}: {err}") from None


def upload(path):
    path = pathlib.Path(path)
    boundary = uuid.uuid4().hex
    mime = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    parts = [
        f'--{boundary}\r\nContent-Disposition: form-data; name="uploadPath"\r\n\r\nmv-ice-queen\r\n',
        f'--{boundary}\r\nContent-Disposition: form-data; name="fileName"\r\n\r\n{path.name}\r\n',
        f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{path.name}"\r\n'
        f"Content-Type: {mime}\r\n\r\n",
    ]
    body = "".join(parts).encode() + path.read_bytes() + f"\r\n--{boundary}--\r\n".encode()
    res = request("POST", UPLOAD, body, {"Content-Type": f"multipart/form-data; boundary={boundary}"})
    if not res.get("success"):
        raise RuntimeError(f"upload failed: {res}")
    return res["data"]["downloadUrl"]


def task_id(res):
    """The task KIE made for a paid request. An answer that does not say yes or no counts as a lost one."""
    if isinstance(res, dict) and res.get("code") not in (None, 200):
        raise RuntimeError(f"createTask failed: {res.get('msg') or res}")
    tid = (res.get("data") or {}).get("taskId") if isinstance(res, dict) else None
    if not tid:
        raise Unsure(f"createTask answered without a task id: {res}")
    return tid


def error_text(error):
    look = " · อาจคิดเครดิตไปแล้ว เปิด https://kie.ai/logs ดูกับผู้ใช้ก่อน อย่าส่งซ้ำเอง" if isinstance(error, Unsure) else ""
    return f"error: {error}{look}"


def run(req_file, out_dir, name=None):
    payload = json.loads(pathlib.Path(req_file).read_text(encoding="utf-8"))
    tid = task_id(request("POST", f"{API}/jobs/createTask", payload))
    print(f"task {tid} ({payload['model']})", flush=True)
    deadline = time.time() + TIMEOUT_SECONDS
    while time.time() < deadline:
        data = request("GET", f"{API}/jobs/recordInfo?taskId={tid}")["data"]
        state = data["state"]
        if state == "success":
            break
        if state == "fail":
            raise RuntimeError(f"task failed: {data.get('failCode')} {data.get('failMsg')}")
        time.sleep(POLL_SECONDS)
    else:
        raise RuntimeError(f"timeout waiting for {tid}")
    result = json.loads(data["resultJson"])
    out = pathlib.Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    stem = name or pathlib.Path(req_file).stem
    urls = result.get("resultUrls", [])
    for i, url in enumerate(urls):
        ext = pathlib.Path(url.split("?")[0]).suffix or ".bin"
        dest = out / (f"{stem}{ext}" if len(urls) == 1 else f"{stem}_{i}{ext}")
        urllib.request.urlretrieve(url, dest)
        print(f"saved {dest}")
    print(f"credits used: {data.get('creditsConsumed')}  time: {data.get('costTime')}s")


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "upload":
        print(upload(sys.argv[2]))
    elif cmd == "run":
        run(sys.argv[2], sys.argv[3], sys.argv[4] if len(sys.argv) > 4 else None)
    elif cmd == "credit":
        print(request("GET", f"{API}/chat/credit")["data"])
    else:
        print(__doc__)


if __name__ == "__main__":
    try:
        main()
    except entitlement.Denied as e:
        sys.exit(entitlement.cli_text(e))
    except (RuntimeError, reviews.Blocked) as e:
        print(error_text(e), file=sys.stderr)
        sys.exit(1)
