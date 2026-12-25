"""One isolated service step. A retry always loads the latest implementation."""
import json
from pathlib import Path
import re
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent/".deps"))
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
try:
    result=Provider(Context())._perform(payload["task"],payload["state"])
except Exception as exc:
    result={"error":str(exc)[:500],"kind":getattr(exc,"kind","technical")}
write(root/"tasks"/identifier/"worker-result.json",result)

