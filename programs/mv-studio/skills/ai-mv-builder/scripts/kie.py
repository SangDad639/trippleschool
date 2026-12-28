"""Minimal KIE.ai client: upload / create / wait / download.

Usage:
  py kie.py upload <local_file>                       -> prints public URL (24h)
  py kie.py run <request.json> <out_dir> [name]       -> create task, wait, download results
  py kie.py credit
"""
import json
import mimetypes
import os
import pathlib
import sys
import time
import urllib.request
import uuid

ROOT = pathlib.Path(__file__).resolve().parent.parent
API = "https://api.kie.ai/api/v1"
UPLOAD = "https://kieai.redpandaai.co/api/file-stream-upload"
POLL_SECONDS = 10
TIMEOUT_SECONDS = 60 * 60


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
    sys.exit("KIE_API_KEY not found in env or any parent .env")


def mv_studio_root():
    """The MV Studio folder this copy of the skill belongs to: the installer's marker, or its own place inside the
    app. Never a folder above the working directory: its code would run. None when there is none."""
    here = pathlib.Path(__file__).resolve()
    marker = here.parents[1] / ".mvstudio"  # written by MV Studio's install.py into every installed skill
    candidates = []
    if marker.is_file():
        candidates.append(pathlib.Path(marker.read_text(encoding="utf-8").strip()))
    candidates += here.parents[3:4]
    return next((d for d in candidates if (d / "tools" / "entitlement.py").is_file()), None)


def require_entitlement():
    """MV Studio is paid only: ask the server before every request KIE bills."""
    root = mv_studio_root()
    if root is None:
        sys.exit("หาโปรแกรม MV Studio ไม่เจอ จึงตรวจสิทธิ์ไม่ได้ · ใช้เครื่องมือนี้จาก MV Studio ที่ติดตั้งแล้ว")
    sys.path.insert(0, str(root / "tools"))
    import entitlement
    try:
        entitlement.require("create")
    except entitlement.Denied as e:
        sys.exit(entitlement.cli_text(e))


def request(method, url, body=None, headers=None):
    if method == "POST" and url == f"{API}/jobs/createTask":  # the only request KIE bills
        require_entitlement()
    hdrs = {"Authorization": f"Bearer {api_key()}", **(headers or {})}
    if isinstance(body, (dict, list)):
        body = json.dumps(body).encode()
        hdrs["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=body, method=method, headers=hdrs)
    try:
        with urllib.request.urlopen(req, timeout=300) as resp:
            return json.loads(resp.read())
    except urllib.error.HTTPError as err:
        sys.exit(f"HTTP {err.code} {url}: {err.read().decode(errors='replace')}")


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
        sys.exit(f"upload failed: {res}")
    return res["data"]["downloadUrl"]


def run(req_file, out_dir, name=None):
    payload = json.loads(pathlib.Path(req_file).read_text(encoding="utf-8"))
    res = request("POST", f"{API}/jobs/createTask", payload)
    if res.get("code") != 200:
        sys.exit(f"createTask failed: {res}")
    task_id = res["data"]["taskId"]
    print(f"task {task_id} ({payload['model']})", flush=True)
    deadline = time.time() + TIMEOUT_SECONDS
    while time.time() < deadline:
        data = request("GET", f"{API}/jobs/recordInfo?taskId={task_id}")["data"]
        state = data["state"]
        if state == "success":
            break
        if state == "fail":
            sys.exit(f"task failed: {data.get('failCode')} {data.get('failMsg')}")
        time.sleep(POLL_SECONDS)
    else:
        sys.exit(f"timeout waiting for {task_id}")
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


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "upload":
        print(upload(sys.argv[2]))
    elif cmd == "run":
        run(sys.argv[2], sys.argv[3], sys.argv[4] if len(sys.argv) > 4 else None)
    elif cmd == "credit":
        print(request("GET", f"{API}/chat/credit")["data"])
    else:
        print(__doc__)
