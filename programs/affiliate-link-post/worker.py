"""One isolated service step. A retry always loads the latest implementation."""
import json
from pathlib import Path
import re
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent/".deps"))
from folder_lock import FolderInUse, lock_folder
from providers import Provider, write
root=Path(sys.argv[1]).resolve()
identifier=sys.argv[2]
if not re.fullmatch("[a-f0-9]{32}",identifier):raise ValueError("Invalid task")
payload=json.loads(sys.stdin.buffer.read())
class Context:
    def __init__(self):
        self.root=root
    def snapshot(self):
        return payload["state"]
def claim_task():
    """A step outlives a closed program. Its claim stops a reopened one starting it again."""
    try:return lock_folder(root/"tasks"/identifier)
    except FolderInUse:raise RuntimeError("ขั้นตอนก่อนหน้าของงานนี้ยังทำงานอยู่ จะลองใหม่เอง") from None
try:
    claim=claim_task()  # never closed here: Windows frees it when this process ends
    result=Provider(Context())._perform(payload["task"],payload["state"])
except Exception as exc:
    result={"error":str(exc)[:500],"kind":getattr(exc,"kind","technical")}
write(root/"tasks"/identifier/"worker-result.json",result)

