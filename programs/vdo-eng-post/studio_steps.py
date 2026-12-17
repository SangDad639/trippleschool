"""Read only the current task's production outputs."""
import hashlib
import json
import re

STEPS = ("เครดิต", "บทและฉาก", "ภาพตัวละครและฉาก", "เสียงพากย์", "ซับและวิดีโอ")


def run_folder(folder, config, task):
    content = json.dumps([task.get("direction") or config["theme"], config.get("narration"),
                          config["template"], config["voice"], task["title"], task["story"],
                          task["seconds"]], ensure_ascii=False)
    if config.get("cutStyle", "classic") != "classic":
        content += "|cut=" + config["cutStyle"]
    if config.get("tone"):
        content += "|tone=" + json.dumps(config["tone"], ensure_ascii=False)
    if task.get("stepNotes"):
        content += json.dumps(task["stepNotes"], ensure_ascii=False, sort_keys=True)
    adapted = task.get("adaptedScript", {})
    if all(adapted.get(k) == task.get(k) for k in ("title", "story", "seconds")) and adapted.get("text"):
        content += "|script=" + adapted["text"]
    def location(text):
        fingerprint = hashlib.sha256(text.encode()).hexdigest()[:12]
        return folder / "chat-motion" / f"{task['id']}-{fingerprint}"

    # Keep old stage files viewable, but never reuse a loop plan for new production.
    if task.get("file") == str(location(content) / "clip.mp4"):
        return location(content)
    if config["template"].startswith("[OpusPersonThinking]"):
        content += "|scene-direction-v2"
    if config.get("directionSource") == "idea" and config.get("channelIdea") and task.get("file") != str(location(content) / "clip.mp4"):
        content += "|idea=" + json.dumps(config["channelIdea"], ensure_ascii=False)
    return location(content)


def manifest(folder, config, task):
    run = run_folder(folder, config, task)
    result = dict(script=[], images=[], audio=[])
    if not run.resolve().is_relative_to(folder.resolve()):
        return result
    plan_file = run / "plan.json"
    if plan_file.is_file() and plan_file.resolve().is_relative_to(run.resolve()):
        try:
            plan = json.loads(plan_file.read_text(encoding="utf-8-sig"))["plan"]
            for beat in plan["beats"]:
                result["script"].append(dict(title=beat.get("headline", ""),
                    text=" ".join(p["say"] for p in beat["phrases"]),
                    sub=" ".join(p["sub"] for p in beat["phrases"])))
            if plan.get("cta"):
                result["script"].append(dict(title="ปิดท้าย", text=plan["cta"], sub=""))
        except (OSError, ValueError, TypeError, KeyError):
            result["script"] = []
    for pattern, group in (("assets/set_*.png","images"), ("parts/prop__*.png","images"),
                           ("parts/char_*/*.png","images"), ("voice/*.mp3","audio")):
        for path in sorted(run.glob(pattern)):
            name = path.relative_to(run).as_posix()
            if (re.fullmatch(r"[A-Za-z0-9_/-]+[.](png|mp3)",name) and path.is_file()
                    and path.resolve().is_relative_to(run.resolve()) and path.stat().st_size):
                result[group].append(name)
    return result
