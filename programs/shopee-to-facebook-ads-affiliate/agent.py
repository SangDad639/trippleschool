"""External LLM agent bridge. stdin and stdout use UTF-8 JSON."""

import argparse
import json
import sys
import time
import studio as s
from core import project, read

sys.stdin.reconfigure(encoding="utf-8")
sys.stdout.reconfigure(encoding="utf-8")
p = argparse.ArgumentParser()
p.add_argument("command", choices=["submit", "next", "reply", "status", "publish"])
p.add_argument("id", nargs="?")
p.add_argument("--wait", type=int, default=0)
args = p.parse_args()
if args.command == "submit":
    d = s.create(dict(json.load(sys.stdin), mode="agent"))
    s.run(d, "search")
elif args.command == "next":
    end = time.monotonic() + args.wait
    while True:
        for f in reversed(s.jobs()):
            d = f.parent
            st = read(d / "status.json")
            if st["state"] == "agent":
                print(
                    json.dumps(
                        dict(
                            id=d.name,
                            request=st["request"],
                            data=read(d / st["request"]),
                        ),
                        ensure_ascii=False,
                    )
                )
                sys.exit(0)
        if time.monotonic() >= end:
            print("null")
            sys.exit(0)
        time.sleep(1)
else:
    d = project(args.id)
    status = read(d / "status.json")
    if args.command == "reply":
        value = json.load(sys.stdin)
        if status["state"] != "agent" or value["request"] != status["request"]:
            sys.exit("Request already handled or mismatched")
        file = d / status["request"].replace(".request.", ".reply.")
        with file.open("x", encoding="utf8") as fp:
            json.dump(value["answer"], fp, ensure_ascii=False)
        s.run(d, status["stage"])
    if args.command == "publish":
        if status["state"] != "ready" or (d / "publishing.lock").exists():
            sys.exit("Not ready or already attempted")
        s.authority(d, read(d / "job.json"), read(d / "campaign.json"))
        s.run(d, "publish")
print(json.dumps(dict(id=d.name, status=read(d / "status.json")), ensure_ascii=False))
