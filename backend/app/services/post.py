"""Hands one letter to a mail service, and says exactly how sure it is about the outcome.

There are three answers, and the difference matters:

* it returns            the service accepted the letter
* NotSent               it certainly did not go out, so sending again is safe
* Unsure                the line went dead after the text was handed over. It may have gone out

Plain SMTP can't say more than that. A service with idempotency keys can: asking again with the same key never sends twice.
"""
import base64
import binascii
import hmac
import smtplib
import time
from email.message import EmailMessage
from email.policy import SMTP as WIRE

import httpx

from ..breaker import Open, breaker
from ..config import get_settings

TIMEOUT = 30


class NotSent(Exception):
    def __init__(self, why: str, again: bool, bad_address: bool = False):
        super().__init__(why[:300])
        self.again, self.bad_address = again, bad_address  # worth another try later? is the address itself the problem?


class Down(NotSent):
    """The mail service itself is in trouble. Counts towards its circuit breaker."""


class Unsure(Exception):
    pass


def real() -> bool:
    return get_settings().email_mode != "simulated"


def ready() -> bool:
    s = get_settings()
    return bool(s.smtp_from) and bool({"smtp": s.smtp_host, "resend": s.resend_api_key}.get(s.email_mode))


def _message(to: str, subject: str, body: str, key: str) -> bytes:
    s = get_settings()
    m = EmailMessage(policy=WIRE)
    m["From"], m["To"], m["Subject"] = s.smtp_from, to, " ".join(subject.split())
    m["Message-ID"] = f"<{key}@{s.smtp_from.rsplit('@', 1)[-1].strip('> ')}>"  # lets a person find this exact letter in the mailbox
    m["List-Unsubscribe"] = f"<mailto:{s.smtp_from}?subject=unsubscribe>"
    m.set_content(body, cte="quoted-printable")
    return m.as_bytes()


def _smtp(to: str, subject: str, body: str, key: str) -> str | None:
    s = get_settings()
    raw = _message(to, subject, body, key)
    srv = None

    def need(answer, bad_address=False):
        code, text = answer
        if not 200 <= code < 300:
            raise NotSent(f"{code} {text.decode('utf-8', 'replace')}", again=code < 500, bad_address=bad_address and code >= 500)
    try:
        try:
            srv = smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=TIMEOUT)
            srv.starttls()
            if s.smtp_user:
                srv.login(s.smtp_user, s.smtp_password)
            need(srv.mail(s.smtp_from))
            need(srv.rcpt(to), bad_address=True)
        except smtplib.SMTPAuthenticationError as e:
            raise NotSent(f"The mail server refused our sign-in ({e.smtp_code})", again=False)
        except (OSError, smtplib.SMTPException) as e:  # the text was not handed over yet
            raise Down(str(e) or type(e).__name__, again=True)
        try:
            need(srv.data(raw))
        except smtplib.SMTPDataError as e:  # the server said no before taking the text
            raise NotSent(f"{e.smtp_code} {e.smtp_error!r}", again=e.smtp_code < 500)
        except (OSError, smtplib.SMTPException) as e:
            raise Unsure(f"The connection was lost after the letter was handed over ({type(e).__name__})")
    finally:
        if srv:
            srv.close()
    return None


def _resend(to: str, subject: str, body: str, key: str) -> str | None:
    s = get_settings()
    letter = {"from": s.smtp_from, "to": [to], "subject": " ".join(subject.split()), "text": body, "headers": {"List-Unsubscribe": f"<mailto:{s.smtp_from}?subject=unsubscribe>"}, "tags": [{"name": "delivery", "value": key}]}
    try:
        r = httpx.post("https://api.resend.com/emails", timeout=TIMEOUT, json=letter, headers={"Authorization": f"Bearer {s.resend_api_key}", "Idempotency-Key": key})
    except httpx.HTTPError as e:
        raise Down(f"The mail service could not be reached ({type(e).__name__})", again=True)  # safe: the key stops a second copy
    if r.status_code == 200:
        return r.json().get("id")
    why = r.json().get("message", "") if "json" in r.headers.get("content-type", "") else ""
    busy = r.status_code == 429 or r.status_code >= 500
    raise (Down if busy else NotSent)(f"HTTP {r.status_code} {why}".strip(), again=busy or r.status_code in (408, 409))


def hand_over(mode: str, to: str, subject: str, body: str, key: str) -> str | None:
    """Returns the mail service's own id for the letter, when it has one."""
    if not ready():
        raise NotSent("Email is not connected. Set the mail settings first", again=False)
    try:
        with breaker(f"mail ({mode})").watch(Down, Unsure):
            return {"smtp": _smtp, "resend": _resend}[mode](to, subject, body, key)
    except Open as e:
        raise NotSent(str(e), again=True)


def signed(secret: str, body: bytes, msg_id: str, sent_at: str, signatures: str, within: int = 300) -> bool:
    """Checks that a delivery report really comes from the mail service (the Svix scheme Resend uses) and isn't an old one replayed."""
    try:
        if abs(time.time() - int(sent_at)) > within:
            return False
        want = base64.b64encode(hmac.new(base64.b64decode(secret.removeprefix("whsec_")), f"{msg_id}.{sent_at}.".encode() + body, "sha256").digest())
    except (ValueError, binascii.Error):
        return False
    return any(v == "v1" and hmac.compare_digest(want, sig.encode()) for v, _, sig in (x.partition(",") for x in signatures.split()))
