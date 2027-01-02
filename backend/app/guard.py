"""The outermost layer. Every request passes it: an id, a log line, a size limit, a same-site check and a calm answer to crashes."""
import asyncio
import json
import logging
import re
import time
import uuid

from starlette.concurrency import run_in_threadpool
from starlette.datastructures import Headers, MutableHeaders

from . import watch

log = logging.getLogger("creatorscout.access")
MAX_BODY = 5_500_000  # a little over the largest CSV the import accepts
GOOD_ID = re.compile(r"[A-Za-z0-9._:-]{8,80}")


def setup_logs():
    """One JSON object per line, so a host's log search can filter on any field."""
    h = logging.StreamHandler()
    h.setFormatter(logging.Formatter("%(message)s"))
    log.handlers, log.propagate = [h], False
    log.setLevel(logging.INFO)


def route(scope) -> str:
    """The address as written in the code, such as /api/creators/{cid}, so one page is one line in the numbers."""
    path = getattr(scope.get("route"), "path", None)
    if not path:
        return "unknown address"
    return path if path.startswith("/api") else "/api" + path  # the router may leave its own prefix out


class TooBig(Exception):
    pass


class Guard:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        h, start, status, size = Headers(scope=scope), time.perf_counter(), 0, 0
        asked = h.get("x-request-id", "")
        rid = asked if GOOD_ID.fullmatch(asked) else uuid.uuid4().hex

        async def reply(message):
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                out = MutableHeaders(scope=message)
                out["x-request-id"] = rid
                out.setdefault("cache-control", "no-store")  # answers are private to one person
                out["x-content-type-options"] = "nosniff"
            await send(message)

        async def refuse(code: int, detail: str):
            body = json.dumps({"detail": detail}).encode()
            await reply({"type": "http.response.start", "status": code, "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())]})
            await reply({"type": "http.response.body", "body": body})

        async def read():
            nonlocal size
            message = await receive()
            size += len(message.get("body", b""))
            if size > MAX_BODY:  # counted as it arrives, because Content-Length can be missing or wrong
                raise TooBig
            return message

        error = None
        try:
            # The cookie is SameSite=Lax already. This also refuses a form or script on another site in browsers that get that wrong.
            if scope["method"] not in ("GET", "HEAD", "OPTIONS") and h.get("sec-fetch-site") == "cross-site":
                await refuse(403, "This has to come from CreatorScout itself")
            elif h.get("content-length", "0").isdigit() and int(h.get("content-length", "0")) > MAX_BODY:
                await refuse(413, "That is too big to send")
            else:
                await self.app(scope, read, reply)
        except Exception as e:
            error = type(e).__name__
            if not isinstance(e, TooBig):
                logging.getLogger("creatorscout").exception("Request %s failed", rid)
                await run_in_threadpool(watch.record, e, f"{scope['method']} {route(scope)}", rid)
            if not status:
                await (refuse(413, "That is too big to send") if isinstance(e, TooBig) else refuse(500, f"Something broke on our side. Quote {rid[:8]} if you report it"))
        finally:
            ms = (time.perf_counter() - start) * 1000
            watch.times.add(route(scope), status, ms)
            if watch.times.due:
                await run_in_threadpool(watch.times.flush)
            # No query strings, bodies, cookies or addresses: those can hold personal details.
            log.info(json.dumps({"id": rid, "method": scope["method"], "path": scope["path"], "status": status, "ms": round(ms), **({"error": error} if error else {})}))


class Bulkhead:
    """Lets in only as many requests as there are database connections to serve them. The rest wait in a cheap line.

    Without it, a busy minute locks up: each request inside holds a connection and waits for a worker thread, while every
    worker thread waits for a connection. Past a certain length the line answers "busy" at once, which is kinder than a
    page that hangs, and lets the server recover."""

    def __init__(self, app, at_once: int, line: int = 200):
        self.app, self.line, self.waiting, self.room = app, line, 0, asyncio.Semaphore(at_once)

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        if self.waiting >= self.line:
            body = b'{"detail":"Many people are here right now. Try again in a moment"}'
            await send({"type": "http.response.start", "status": 503, "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode()), (b"retry-after", b"2")]})
            return await send({"type": "http.response.body", "body": body})
        # Take in the whole body first, so a slow sender keeps no one else out.
        held = [await receive()]
        while held[-1].get("more_body"):
            held.append(await receive())

        async def replay():
            return held.pop(0) if held else await receive()
        self.waiting += 1
        try:
            await self.room.acquire()
        finally:
            self.waiting -= 1
        try:
            await self.app(scope, replay, send)
        finally:
            self.room.release()
