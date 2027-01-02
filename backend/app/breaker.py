"""Circuit breakers. When an outside service keeps failing, stop asking it for a moment.

Without one, every request would wait out the full timeout of a service that is down, and a struggling service would
get even more traffic. After `FAILS` failures in a row the breaker opens and callers are told at once. After `REST`
seconds one caller may try again: if that works everything goes on, and if not the rest starts over.

Each copy of the server keeps its own count. That needs no shared state, and each one finds out within a few calls.
"""
import threading
import time
from contextlib import contextmanager

from opentelemetry.trace import SpanKind

from .trace import tracer

FAILS, REST = 5, 30.0


class Open(RuntimeError):
    """The service was left alone, because it just failed several times."""


class Breaker:
    def __init__(self, name: str):
        self.name, self.lock = name, threading.Lock()
        self.fails, self.until, self.trying = 0, 0.0, False

    @property
    def state(self) -> str:
        return "closed" if self.fails < FAILS else "open" if time.monotonic() < self.until else "half-open"

    def _enter(self):
        with self.lock:
            if self.fails < FAILS:
                return
            if self.trying or time.monotonic() < self.until:
                raise Open(f"{self.name} is not answering. Try again in a minute")
            self.trying = True

    def _leave(self, ok: bool):
        with self.lock:
            self.trying = False
            self.fails = 0 if ok else self.fails + 1
            if self.fails >= FAILS:
                self.until = time.monotonic() + REST

    @contextmanager
    def watch(self, *failures: type[Exception]):
        """Only the given exceptions count against the service. Any other outcome means that it answered."""
        self._enter()
        ok = True
        try:
            with tracer.start_as_current_span(f"ask {self.name}", kind=SpanKind.CLIENT, record_exception=False):  # the message may quote what was asked
                yield
        except failures:
            ok = False
            raise
        finally:
            self._leave(ok)


_all: dict[str, Breaker] = {}


def breaker(name: str) -> Breaker:
    return _all.setdefault(name, Breaker(name))


def states() -> dict[str, str]:
    return {k: b.state for k, b in list(_all.items())}
