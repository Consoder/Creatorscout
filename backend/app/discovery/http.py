import ipaddress
import socket
import threading
import time
from contextlib import contextmanager
from urllib.parse import urljoin, urlparse

import httpx

from ..breaker import Open, breaker
from ..config import get_settings


class SourceError(RuntimeError):
    """A discovery source failed. The message is shown to the user."""


def user_agent() -> str:
    """Wikimedia's documented format: client/version (contact) library/version."""
    s = get_settings()
    contact = f" ({s.http_contact})" if s.http_contact else ""
    return f"{s.http_user_agent}{contact} httpx/{httpx.__version__}"


class Down(SourceError):
    """The source itself is in trouble. Counts towards its circuit breaker."""


# Wikimedia robot policy: one request at a time, under 5 per second. Open Library asks for restraint too.
_gate: dict[str, tuple[threading.Lock, list]] = {}
MIN_GAP = {"wikimedia": 0.25, "openlibrary": 0.35}


@contextmanager
def polite(host: str):
    group = "wikimedia" if host.endswith(("wikidata.org", "wikipedia.org")) else "openlibrary" if host.endswith("openlibrary.org") else None
    if not group:
        yield
        return
    lock, last = _gate.setdefault(group, (threading.Lock(), [0.0]))
    with lock:
        time.sleep(max(0, last[0] + MIN_GAP[group] - time.monotonic()))
        try:
            yield
        finally:
            last[0] = time.monotonic()


def client(timeout: float = 30) -> httpx.Client:
    s = get_settings()
    transport = httpx.HTTPTransport(local_address="0.0.0.0" if s.http_force_ipv4 else None, retries=1)
    return httpx.Client(transport=transport, timeout=timeout, headers={"User-Agent": user_agent()})


def get_json(c: httpx.Client, url: str, params: dict | None = None, attempts: int = 3) -> dict:
    host = urlparse(url).hostname
    try:
        with breaker(host).watch(Down):
            return _get_json(c, url, params, attempts, host)
    except Open as e:
        raise SourceError(str(e))


def _get_json(c: httpx.Client, url: str, params: dict | None, attempts: int, host: str) -> dict:
    last, trouble = "", Down
    for n in range(attempts):
        if n:
            time.sleep(wait)
        wait = 2 ** n
        try:
            with polite(host):
                r = c.get(url, params=params)
        except httpx.HTTPError as e:
            last = type(e).__name__
            continue
        if r.status_code == 200:
            data = r.json()
            err = data.get("error") if isinstance(data, dict) else None
            if not err:
                return data
            # MediaWiki reports failures inside a 200. Reading that as "no results" would lose authors silently.
            last = f"API error: {err.get('code', 'unknown') if isinstance(err, dict) else err}"
            continue
        last = f"HTTP {r.status_code}"
        if r.status_code not in (429, 500, 502, 503, 504):
            trouble = SourceError  # it answered, it just has nothing for this question
            break
        retry_after = r.headers.get("retry-after", "")
        if retry_after.isdigit():
            wait = min(int(retry_after), 30)
    raise trouble(f"{host} did not return data ({last})")


def assert_public_url(url: str):
    """Author websites come from imported data, so never let one point at our own network."""
    p = urlparse(url)
    if p.scheme not in ("http", "https") or not p.hostname:
        raise SourceError("Only http and https websites can be read")
    try:
        infos = socket.getaddrinfo(p.hostname, None)
    except (socket.gaierror, UnicodeError):
        raise SourceError(f"{p.hostname} could not be found")
    if any(not ipaddress.ip_address(i[4][0].split("%")[0]).is_global for i in infos):
        raise SourceError(f"{p.hostname} is not a public address")


def get_public_page(c: httpx.Client, url: str, max_bytes: int = 600_000) -> tuple[str, str, int]:
    """Return (final url, text, status), checking every redirect hop."""
    for _ in range(4):
        assert_public_url(url)
        with c.stream("GET", url) as r:
            if r.is_redirect:
                url = urljoin(url, r.headers.get("location", ""))
                continue
            body = b""
            for chunk in r.iter_bytes():
                body += chunk
                if len(body) > max_bytes:
                    break
            return url, body.decode(r.encoding or "utf-8", "replace"), r.status_code
    raise SourceError("Too many redirects")
