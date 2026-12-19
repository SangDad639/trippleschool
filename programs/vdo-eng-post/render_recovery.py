"""Durable, correlated repair requests between a render run and its Codex conversation."""
import asyncio
import hashlib
import json
import math
from pathlib import Path
import re
import time
import uuid
import weakref

import chat_agent
from core import read, write

_locks = weakref.WeakKeyDictionary()
_SECRET_KEYS = {"kie", "social", "apikey", "authorization", "cookie", "cookies", "accesstoken",
                "refreshtoken", "password", "secret", "clientsecret", "token", "session", "sessionid",
                "credential", "credentials"}
_AUTH = re.compile(r"\b(?:Bearer|Apikey)\s+[^\s\"'<>]+", re.IGNORECASE)
_QUERY_SECRET = re.compile(r"([?&](?:token|key|api[-_]?key|sig|signature|access_token)=)[^&#\s]+", re.IGNORECASE)
_MAX_REPLY_BYTES = 2_000_000


def _safe(value):
    """Context is intentionally shared with the chat; credentials never belong in that context."""
    if isinstance(value, dict):
        return {str(key): _safe(item) for key, item in value.items() if not _secret_key(key)}
    if isinstance(value, (list, tuple)):
        return [_safe(item) for item in value]
    if isinstance(value, str):
        return _QUERY_SECRET.sub(r"\1[redacted]", _AUTH.sub("[redacted authorization]", value))
    if value is None or isinstance(value, (bool, int)):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    return str(value)


def _secret_key(key):
    normalized = re.sub(r"[^a-z]", "", str(key).lower())
    return (normalized in _SECRET_KEYS or normalized.endswith(("apikey", "accesstoken", "refreshtoken",
                                                              "password", "clientsecret"))
            or normalized.startswith("cookie"))


def _digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                     separators=(",", ":"), allow_nan=False).encode("utf8")).hexdigest()


def paths(run, stage):
    if not isinstance(stage, str) or not 1 <= len(stage) <= 100:
        raise ValueError("ขั้นตอนซ่อมงานไม่ถูกต้อง")
    slug = re.sub(r"[^a-z0-9_-]", "-", stage.lower()).strip("-")[:24] or "stage"
    directory = Path(run).resolve() / "recovery" / (slug + "-" + _digest(stage)[:8])
    return directory / "request.json", directory / "reply.json"


def _record(path):
    try:
        data = read(path)
    except (OSError, ValueError):
        return None
    if (not isinstance(data, dict) or data.get("version") != 1
            or not re.fullmatch(r"[a-f0-9]{32}", str(data.get("requestId", "")))
            or type(data.get("revision")) is not int or data["revision"] < 1):
        return None
    return data


def _advance(request, *, error, candidate, input_digest=None):
    request.update(revision=request["revision"] + 1, status="waiting", delivery="pending",
                   attempts=0, nextSendAt=0, error=error, candidate=candidate, updatedAt=time.time())
    for key in ("sentAt", "consumedAt", "readyAt"):
        request.pop(key, None)
    if input_digest is not None:
        request["inputDigest"] = input_digest


def metadata(run, stage):
    path, reply = paths(run, stage)
    request = _record(path)
    if request is None:
        return dict(status="none", stage=stage, attempts=0, note="")
    delivery = request.get("delivery", "pending")
    note = ("รับผลแก้จากแชทแล้ว" if request.get("status") in ("reply_ready", "complete") else
            "รอผลแก้จากแชท" if delivery == "sent" else "กำลังส่งงานให้แชทแก้ต่อ")
    return dict(requestId=request["requestId"], revision=request["revision"],
                status=request.get("status", "waiting"), stage=request["stage"], delivery=delivery,
                attempts=request.get("attempts", 0), nextSendAt=request.get("nextSendAt", 0), note=note,
                requestPath=str(path), replyPath=str(reply))


def mark_consumed(run, stage):
    path, _ = paths(run, stage)
    request = _record(path)
    if request:
        request.update(status="complete", consumedAt=time.time(), updatedAt=time.time())
        write(path, request)


def reject(run, *, stage, error, candidate):
    """Keep an invalid answer and ask for a fresh revision, including identical bad answers."""
    path, reply = paths(run, stage)
    request = _record(path)
    if request is None:
        return
    safe_error, safe_candidate = _safe(str(error)), _safe(candidate)
    _advance(request, error=safe_error, candidate=safe_candidate,
             input_digest=_digest([safe_candidate, safe_error]))
    if reply.is_file() and reply.stat().st_size <= _MAX_REPLY_BYTES:
        request["ignoredReplyDigest"] = hashlib.sha256(reply.read_bytes()).hexdigest()
    write(path, request)


def _read_reply(reply, request):
    """Return (result, malformed); old correlated responses are simply ignored."""
    if not reply.is_file():
        return None, False
    if reply.resolve().parent != reply.parent.resolve():
        return None, False
    if reply.stat().st_size > _MAX_REPLY_BYTES:
        digest = "oversize:" + str(reply.stat().st_size)
        if digest == request.get("ignoredReplyDigest"):
            return None, False
        request["ignoredReplyDigest"] = digest
        return None, True
    raw = reply.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    if digest == request.get("ignoredReplyDigest"):
        return None, False
    try:
        data = json.loads(raw.decode("utf-8-sig"))
    except (ValueError, UnicodeError):
        request["ignoredReplyDigest"] = digest
        return None, True
    if not isinstance(data, dict):
        request["ignoredReplyDigest"] = digest
        return None, True
    correlation = ("requestId", "revision", "fingerprint")
    if any(key not in data for key in correlation):
        request["ignoredReplyDigest"] = digest
        return None, True
    if type(data["revision"]) is not int:
        request["ignoredReplyDigest"] = digest
        return None, True
    if any(data[key] != request[key] for key in correlation):
        return None, False
    if data.get("status") != "complete" or not isinstance(data.get("result"), dict):
        request["ignoredReplyDigest"] = digest
        return None, True
    return _safe(data["result"]), False


async def exchange(run, *, stage, context, candidate, error, schema, checkpoint):
    """Return a correlated repair or wait durably, without re-running a paid provider call."""
    request_path, reply_path = paths(run, stage)
    loop_locks = _locks.setdefault(asyncio.get_running_loop(), {})
    async with loop_locks.setdefault(str(request_path), asyncio.Lock()):
        checkpoint()
        safe_context, safe_candidate = _safe(context), _safe(candidate)
        safe_error, safe_schema = _safe(str(error)), _safe(schema)
        fingerprint = _digest([stage, safe_context, safe_schema])
        input_digest = _digest([safe_candidate, safe_error])
        request = _record(request_path)
        if request is None or request.get("fingerprint") != fingerprint:
            request = dict(version=1, requestId=uuid.uuid4().hex, revision=1, fingerprint=fingerprint,
                           inputDigest=input_digest, stage=stage, context=safe_context,
                           candidate=safe_candidate, error=safe_error, schema=safe_schema,
                           status="waiting", delivery="pending", attempts=0, nextSendAt=0,
                           createdAt=time.time(), updatedAt=time.time())
            write(request_path, request)
        elif request.get("inputDigest") != input_digest or request.get("status") == "complete":
            _advance(request, error=safe_error, candidate=safe_candidate, input_digest=input_digest)
            write(request_path, request)

        try:
            result, malformed = _read_reply(reply_path, request)
        except OSError:
            result, malformed = None, False  # A chat may still be replacing its output atomically.
        if malformed:
            _advance(request, error=request["error"] + "\nคำตอบแชทผิดรูปแบบ กรุณาส่ง JSON envelope ให้ครบ",
                     candidate=request["candidate"])
            write(request_path, request)
        if result is not None:
            request.update(status="reply_ready", readyAt=time.time(), updatedAt=time.time())
            write(request_path, request)
            checkpoint()
            return result

        now = time.time()
        if request.get("delivery") != "sent" and now >= request.get("nextSendAt", 0):
            # Persist a lease before awaiting the CLI: polling/restart cannot flood the conversation.
            request.update(delivery="dispatching", attempts=request.get("attempts", 0) + 1,
                           nextSendAt=now + 60, updatedAt=now)
            write(request_path, request)
            try:
                checkpoint()
                await chat_agent.queue_render_issue(request_path, reply_path)
            except asyncio.CancelledError:
                raise
            except Exception:
                request.update(delivery="pending", nextSendAt=now + min(300, 15 * 2 ** min(request["attempts"], 5)))
            else:
                request.update(delivery="sent", sentAt=time.time())
            request["updatedAt"] = time.time()
            write(request_path, request)
        checkpoint()
        raise chat_agent.WaitingForChat()
