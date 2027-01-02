"""Letters meet a mail server that refuses, hangs up half way, or works. And our own server stops at the worst moments."""
import base64
import hmac
import json
import smtplib
import socketserver
import threading
import time
from datetime import timedelta

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, update

from app import models as m
from app.config import get_settings
from app.main import app
from app.models import now
from app.services import creators, outreach, post

from .test_together import approved


class Server(socketserver.ThreadingTCPServer):
    """A real SMTP conversation over a real socket. `script` decides where it misbehaves."""
    allow_reuse_address, daemon_threads = True, True

    def __init__(self, script):
        self.script, self.letters = script, []
        super().__init__(("127.0.0.1", 0), Talk)


class Talk(socketserver.StreamRequestHandler):
    def handle(self):
        say, script = lambda x: self.wfile.write(x.encode() + b"\r\n"), self.server.script
        say(script.get("hello", "220 ready"))
        while line := self.rfile.readline():
            word = line[:4].upper().strip()
            if word == b"DATA":
                say("354 go on")
                text = b""
                while (x := self.rfile.readline()) != b".\r\n":
                    text += x
                if script.get("hang up"):
                    self.server.letters.append(text)
                    return
                if script.get("data", "250").startswith("250"):
                    self.server.letters.append(text)
                say(script.get("data", "250 taken"))
            else:
                say(script.get(word.decode().lower(), "250 ok"))


@pytest.fixture
def smtp(monkeypatch):
    servers = []
    monkeypatch.setattr(smtplib.SMTP, "starttls", lambda self: self.ehlo())  # the test server has no certificate

    def start(**script):
        srv = Server({k.replace("_", " "): v for k, v in script.items()})
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        servers.append(srv)
        for k, v in dict(email_mode="smtp", smtp_host="127.0.0.1", smtp_port=srv.server_address[1], smtp_from="us@example.org", daily_send_limit=20).items():
            monkeypatch.setattr(get_settings(), k, v)
        return srv
    yield start
    for s in servers:
        s.shutdown()
        s.server_close()


@pytest.fixture
def letter(db, qualified):
    qualified.stage, qualified.contact_status = "approved", "verified"
    return approved(db, qualified)


def state(db, d):
    db.expire_all()
    row = db.scalar(select(m.Delivery).where(m.Delivery.draft_id == d.id).order_by(m.Delivery.id.desc()).limit(1))
    return d.status, row.state, row


def sent_events(db):
    return db.scalar(select(func.count(m.OutreachEvent.id)).where(m.OutreachEvent.event == "sent"))


def due(db):
    db.execute(update(m.Delivery).values(next_try_at=now() - timedelta(seconds=1)))
    db.commit()


def test_a_letter_goes_out_whole(db, smtp, letter):
    srv = smtp()
    letter.subject, letter.body = "Élise, une question", "Bonjour,\n.a line that starts with a dot\nÀ bientôt"
    outreach.send(db, letter, None)
    draft, out, row = state(db, letter)
    assert (draft, out, row.address) == ("sent", "sent", None)
    text = srv.letters[0]
    assert f"<{row.key}@example.org>".encode() in text and b"List-Unsubscribe" in text and b"\r\n..a line" in text and b"=C3=80 bient" in text


@pytest.mark.parametrize("script", [{"hello": "421 busy"}, {"rcpt": "451 try later"}, {"data": "452 full"}])
def test_a_passing_problem_is_tried_again_and_sent_once(db, smtp, letter, script):
    smtp(**script)
    outreach.send(db, letter, None)
    draft, out, row = state(db, letter)
    assert (draft, out, row.attempts) == ("sending", "waiting", 1) and row.next_try_at > now() and outreach.sweep_outbox() == 0
    key, good = row.key, smtp()
    due(db)
    assert outreach.sweep_outbox() == 1
    draft, out, row = state(db, letter)
    assert (draft, out, row.attempts, row.key) == ("sent", "sent", 2, key) and len(good.letters) == 1 and sent_events(db) == 1


def test_it_gives_up_after_five_tries(db, smtp, letter):
    smtp(rcpt="451 try later")
    outreach.send(db, letter, None)
    for _ in range(6):
        due(db)
        outreach.sweep_outbox()
    draft, out, row = state(db, letter)
    assert (draft, out, row.attempts) == ("failed", "failed", 5) and sent_events(db) == 0


def test_an_address_the_server_does_not_know_is_marked(db, smtp, letter, qualified):
    smtp(rcpt="550 no such mailbox")
    outreach.send(db, letter, None)
    assert state(db, letter)[:2] == ("failed", "failed") and qualified.contact_status == "invalid" and qualified.stage == "approved"


def test_a_line_that_drops_after_the_text_is_never_sent_again_by_itself(db, login, smtp, letter, qualified):
    srv, api = smtp(hang_up=True), login()
    assert api.post(f"/api/drafts/{letter.id}/send").json()["status"] == "unsure"
    for _ in range(3):
        due(db)
        outreach.sweep_outbox()
    assert len(srv.letters) == 1 and state(db, letter)[:2] == ("unsure", "unsure") and sent_events(db) == 0
    assert db.scalar(select(m.Task.id).where(m.Task.kind == "delivery", m.Task.status == "open"))
    assert api.post(f"/api/drafts/{letter.id}/settle", json={"arrived": True}).json()["status"] == "sent"
    assert sent_events(db) == 1 and not db.scalar(select(m.Task.id).where(m.Task.kind == "delivery", m.Task.status == "open"))
    assert api.post(f"/api/drafts/{letter.id}/settle", json={"arrived": True}).status_code == 409


def test_if_it_did_not_arrive_it_can_be_sent_again(db, login, smtp, letter):
    smtp(hang_up=True)
    api = login()
    api.post(f"/api/drafts/{letter.id}/send")
    assert api.post(f"/api/drafts/{letter.id}/settle", json={"arrived": False}).json()["status"] == "approved"
    smtp()
    assert api.post(f"/api/drafts/{letter.id}/send").json()["status"] == "sent" and sent_events(db) == 1


def test_an_answer_proves_it_arrived(db, smtp, letter, qualified):
    smtp(hang_up=True)
    outreach.send(db, letter, None)
    outreach.record_reply(db, qualified, "Oui, avec plaisir !")
    db.commit()
    assert state(db, letter)[:2] == ("sent", "sent") and qualified.stage == "interested"


def crash(db, d, mode):
    """Our server dies between handing the letter over and writing down the outcome."""
    db.execute(update(m.OutreachDraft).values(status="sending"))
    row = m.Delivery(draft_id=d.id, creator_id=d.creator_id, key="k" * 32, provider=mode, address="elise@example.com", state="sending", attempts=1, started_at=now() - timedelta(minutes=6))
    db.add(row)
    db.commit()


def test_after_a_crash_plain_smtp_asks_a_person(db, smtp, letter):
    srv = smtp()
    crash(db, letter, "smtp")
    outreach.sweep_outbox()
    assert state(db, letter)[:2] == ("unsure", "unsure") and srv.letters == []


def test_a_crash_before_the_first_try_loses_nothing(db, smtp, letter):
    srv = smtp()
    crash(db, letter, "smtp")
    db.execute(update(m.Delivery).values(state="waiting", attempts=0, started_at=None))
    db.commit()
    assert outreach.sweep_outbox() == 0  # it may be about to start
    db.execute(update(m.Delivery).values(created_at=now() - timedelta(minutes=6)))
    db.commit()
    assert outreach.sweep_outbox() == 1 and state(db, letter)[0] == "sent" and len(srv.letters) == 1


def test_someone_who_opts_out_while_a_letter_waits_does_not_get_it(db, smtp, letter, qualified):
    smtp(hello="421 busy")
    outreach.send(db, letter, None)
    outreach.suppress(db, qualified, "Asked not to be contacted")
    db.commit()
    good = smtp()
    due(db)
    outreach.sweep_outbox()
    assert good.letters == [] and state(db, letter)[:2] == ("rejected", "failed")


# --- A service with idempotency keys and delivery reports ---
SECRET = "whsec_" + base64.b64encode(b"a secret of the mail service").decode()


@pytest.fixture
def resend(monkeypatch):
    """Behaves as Resend documents it: the same key gives the same answer and no second letter."""
    box, seen = [], {}
    for k, v in dict(email_mode="resend", resend_api_key="re_test", smtp_from="us@example.org", resend_webhook_secret=SECRET).items():
        monkeypatch.setattr(get_settings(), k, v)
    trouble = []

    def answer(url, *, json, headers, timeout):
        key = headers["Idempotency-Key"]
        if key not in seen:
            seen[key] = f"id-{len(seen)}"
            box.append(json)
        if trouble:
            raise trouble.pop()
        return httpx.Response(200, json={"id": seen[key]})
    monkeypatch.setattr(post.httpx, "post", answer)
    box_ = type("Box", (), {"letters": box, "trouble": trouble})
    return box_


def tell(kind, *, secret=SECRET, at=None, **data):
    body, at = json.dumps({"type": f"email.{kind}", "data": data}).encode(), str(int(at or time.time()))
    sig = base64.b64encode(hmac.new(base64.b64decode(secret[6:]), f"msg_1.{at}.".encode() + body, "sha256").digest()).decode()
    return TestClient(app).post("/api/mail/reports", content=body, headers={"svix-id": "msg_1", "svix-timestamp": at, "svix-signature": f"v1,{sig}"}).status_code


def test_a_lost_answer_is_asked_again_without_a_second_letter(db, resend, letter):
    resend.trouble.append(httpx.ReadTimeout("slow"))
    outreach.send(db, letter, None)
    assert state(db, letter)[1] == "waiting" and len(resend.letters) == 1
    due(db)
    outreach.sweep_outbox()
    assert state(db, letter)[:2] == ("sent", "sent") and len(resend.letters) == 1 and state(db, letter)[2].provider_id == "id-0"


def test_after_a_crash_the_key_makes_it_safe_to_ask_again(db, resend, letter):
    crash(db, letter, "resend")
    outreach.sweep_outbox()
    assert state(db, letter)[:2] == ("sent", "sent") and len(resend.letters) == 1


def test_a_key_the_service_has_forgotten_is_not_used_again(db, resend, letter):
    crash(db, letter, "resend")
    db.execute(update(m.Delivery).values(created_at=now() - timedelta(hours=30)))
    db.commit()
    outreach.sweep_outbox()
    assert state(db, letter)[1] == "unsure" and resend.letters == []


def test_delivery_reports(db, resend, letter, qualified):
    outreach.send(db, letter, None)
    key = state(db, letter)[2].key
    assert [tell("delivered", email_id="id-0"), tell("delivered", tags={"delivery": key})] == [204, 204]
    assert state(db, letter)[1] == "delivered" and db.scalar(select(func.count(m.OutreachEvent.id)).where(m.OutreachEvent.event == "delivered")) == 1
    assert tell("bounced", email_id="id-0", bounce={"message": "mailbox closed"}) == 204
    assert state(db, letter)[1] == "bounced" and qualified.contact_status == "bounced"
    db.scalar(select(m.OutreachEvent).where(m.OutreachEvent.event == "sent")).created_at = now() - timedelta(days=9)
    db.commit()
    assert outreach.queue_followups(db) == 0  # no second letter to an address that doesn't work
    assert tell("complained", email_id="id-0") == 204
    db.expire_all()
    assert qualified.suppressed and qualified.stage == "rejected"


def test_a_report_that_arrives_before_our_own_answer_counts_once(db, resend, letter, monkeypatch):
    real = post.hand_over

    def slow(*a):
        got = real(*a)
        assert tell("delivered", tags={"delivery": a[-1]}, email_id=got) == 204
        return got
    monkeypatch.setattr(post, "hand_over", slow)
    outreach.send(db, letter, None)
    assert state(db, letter)[:2] == ("sent", "delivered") and sent_events(db) == 1


def test_only_signed_and_fresh_reports_count(db, resend, letter):
    outreach.send(db, letter, None)
    other = "whsec_" + base64.b64encode(b"someone else").decode()
    assert [tell("bounced", email_id="id-0", secret=other), tell("bounced", email_id="id-0", at=time.time() - 900), tell("bounced", email_id="unknown")] == [401, 401, 204]
    assert state(db, letter)[1] == "sent"


def test_the_signature_matches_the_example_in_the_svix_documentation(monkeypatch):
    monkeypatch.setattr(post.time, "time", lambda: 1731705121)
    args = "whsec_plJ3nmyCDGBKInavdOK15jsl", b'{"event_type":"ping","data":{"success":true}}', "msg_loFOjxBNrRLzqYUf", "1731705121"
    assert post.signed(*args, "v1,bm9wZQ== v1,rAvfW3dJ/X/qxhsaXPOyyCGmRKsaKWcsNccKXlIktD0=")
    assert not post.signed(*args, "v1,bm9wZQ==") and not post.signed(*args, "")


# --- The address itself ---
def test_an_address_is_confirmed_by_a_person_with_a_source(db, login, qualified, monkeypatch):
    api, url = login("member"), f"/api/creators/{qualified.id}"
    assert api.get(url).json()["contact_status"] == "discovered"
    monkeypatch.setattr(creators, "check_address", lambda e: None)
    assert api.post(url + "/contact", json={"status": "verified"}).status_code == 422
    got = api.post(url + "/contact", json={"status": "verified", "source_url": "https://elise.example/contact"}).json()
    assert got["contact_status"] == "verified" and got["contact_source"].endswith("/contact") and got["contact_checked_at"]
    qualified.contact_email = "new@example.com"  # a new address starts from zero
    db.commit()
    assert api.get(url).json()["contact_status"] == "unverified"
    assert login("viewer").get(url).json()["contact_source"] is None
    assert api.post(url + "/contact", json={"status": "invalid"}).json()["contact_status"] == "invalid"


def test_an_address_whose_domain_takes_no_mail_is_refused(monkeypatch):
    from email_validator import EmailUndeliverableError

    def nowhere(email, **k):
        assert k["check_deliverability"]
        raise EmailUndeliverableError("The domain does not accept email.")
    monkeypatch.setattr(creators, "validate_email", nowhere)
    with pytest.raises(creators.BadAddress):
        creators.check_address("a@nowhere.example")
