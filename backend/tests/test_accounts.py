"""Signing in, staying signed in, and getting back in."""
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, update

from app import accounts, models as m
from app.config import get_settings
from app.db import EVERYONE, SessionLocal
from app.main import app
from app.models import now
from app.services import post

OLD, NEW = "correct horse battery", "a brand new password"


def enter(email="manager@example.com", password=OLD, **extra):
    c = TestClient(app, headers={"user-agent": "Mozilla/5.0 (Windows NT 10.0) Chrome/140 Safari/537"})
    return c, c.post("/api/auth/login", json={"email": email, "password": password, **extra})


def works(c):
    return c.get("/api/auth/me").status_code == 200


# --- Sessions ---
def test_a_copied_cookie_dies_when_its_owner_signs_out(login):
    c = login()
    thief = TestClient(app, cookies={"cs_session": c.cookies["cs_session"]})
    assert works(thief) and c.post("/api/auth/logout").status_code == 204
    assert not works(thief)


def test_devices_can_be_seen_and_ended_one_by_one(login):
    here, (other, _), (third, _) = login(), enter(), enter()
    rows = here.get("/api/auth/sessions").json()
    assert len(rows) == 3 and sum(x["this_one"] for x in rows) == 1 and "Chrome on Windows" in {x["device"] for x in rows}
    mine = next(x["id"] for x in other.get("/api/auth/sessions").json() if x["this_one"])
    assert here.delete(f"/api/auth/sessions/{mine}").status_code == 204 and not works(other) and works(third)
    assert here.delete("/api/auth/sessions").status_code == 204 and not works(third) and works(here)


def test_nobody_can_end_another_persons_session(login):
    a, b = login("manager"), login("member")
    sid = b.get("/api/auth/sessions").json()[0]["id"]
    assert a.delete(f"/api/auth/sessions/{sid}").status_code == 404 and works(b)


def test_the_database_never_holds_a_usable_token(db, login):
    token = login().cookies["cs_session"]
    assert db.scalar(select(m.SignedIn.token_hash)) != token and len(token) > 40
    assert not works(TestClient(app, cookies={"cs_session": db.scalar(select(m.SignedIn.token_hash))}))


def test_a_session_ends_by_itself_and_when_the_account_is_switched_off(db, login):
    admin, c = login("admin"), login("member")
    db.execute(update(m.SignedIn).where(m.SignedIn.user_id == select(m.User.id).where(m.User.role == "member").scalar_subquery()).values(expires_at=now() - timedelta(seconds=1)))
    db.commit()
    assert not works(c)
    c, r = enter("member@example.com")
    admin.patch(f"/api/users/{r.json()['id']}", json={"active": False})
    assert not works(c)
    admin.patch(f"/api/users/{r.json()['id']}", json={"active": True})
    assert not works(c)  # switching it back on doesn't revive old sessions


# --- Passwords ---
def test_changing_a_password_signs_out_the_others(login):
    c, (other, _) = login(), enter()
    assert c.post("/api/auth/password", json={"current": "wrong", "password": NEW}).status_code == 403
    assert c.post("/api/auth/password", json={"current": OLD, "password": "short"}).status_code == 422
    assert c.post("/api/auth/password", json={"current": OLD, "password": NEW}).status_code == 204
    assert works(c) and not works(other) and enter()[1].status_code == 401 and enter(password=NEW)[1].status_code == 200


@pytest.fixture
def mailbox(monkeypatch):
    out = []
    for k, v in dict(email_mode="smtp", smtp_host="x", smtp_from="us@example.org", public_url="https://app.example.org/").items():
        monkeypatch.setattr(get_settings(), k, v)
    monkeypatch.setattr(post, "hand_over", lambda mode, to, subject, body, key: out.append((to, body)))
    return out


def token_in(text):
    return re.search(r"https://app\.example\.org/reset#(\S+)", text)[1]


def test_a_reset_link_works_once_and_signs_everyone_out(db, login, mailbox):
    inside, c = login(), TestClient(app)
    assert c.post("/api/auth/forgot", json={"email": "Manager@Example.com"}, headers={"host": "evil.example"}).status_code == 204
    assert mailbox[0][0] == "manager@example.com"
    token = token_in(mailbox[0][1])
    assert token not in str(db.scalars(select(m.PasswordReset.token_hash)).all())
    assert c.post("/api/auth/reset", json={"token": token, "password": NEW}).status_code == 204
    assert not works(inside) and enter(password=NEW)[1].status_code == 200
    assert c.post("/api/auth/reset", json={"token": token, "password": "yet another password"}).status_code == 410


def test_asking_for_a_link_never_tells_who_has_an_account(login, mailbox):
    login()
    c = TestClient(app)
    a, b = (c.post("/api/auth/forgot", json={"email": e}) for e in ("manager@example.com", "nobody@example.com"))
    assert (a.status_code, a.content) == (b.status_code, b.content) and len(mailbox) == 1


def test_an_old_or_replaced_link_is_dead(db, login, mailbox):
    login()
    c = TestClient(app)
    for _ in range(2):
        c.post("/api/auth/forgot", json={"email": "manager@example.com"})
    first, second = (token_in(x[1]) for x in mailbox)
    assert c.post("/api/auth/reset", json={"token": first, "password": NEW}).status_code == 410
    db.execute(update(m.PasswordReset).values(expires_at=now() - timedelta(seconds=1)))
    db.commit()
    assert c.post("/api/auth/reset", json={"token": second, "password": NEW}).status_code == 410


def test_one_link_used_by_eight_people_at_once_lets_one_in(db, login, monkeypatch):
    login()
    token = accounts.reset_link(db, db.scalar(select(m.User))).split("#")[1]
    db.commit()
    gate = threading.Barrier(8)

    def one(_):
        with SessionLocal() as s:
            gate.wait()
            got = accounts.use_link(s, token)
            s.commit()
            return got is not None
    with ThreadPoolExecutor(8) as pool:
        assert sum(pool.map(one, range(8))) == 1


def test_an_admin_can_hand_over_a_link_without_email(login):
    admin, member = login("admin"), login("member")
    uid = member.get("/api/auth/me").json()["id"]
    assert member.post(f"/api/users/{uid}/reset-link").status_code == 403
    token = admin.post(f"/api/users/{uid}/reset-link").json()["link"].split("#")[1]
    assert TestClient(app).post("/api/auth/reset", json={"token": token, "password": NEW}).status_code == 204


# --- Two steps ---
@pytest.mark.parametrize("at,code", [(59, "94287082"), (1111111109, "07081804"), (1111111111, "14050471"), (1234567890, "89005924"), (2000000000, "69279037"), (20000000000, "65353130")])
def test_codes_match_the_examples_in_rfc_6238(at, code):
    assert accounts.code_at(b"12345678901234567890", at // 30, 8) == code


def app_code(key, shift=0):
    import base64
    return accounts.code_at(base64.b32decode(key), int(time.time()) // 30 + shift)


@pytest.fixture
def two_step(db, login):
    c = login()
    key = c.post("/api/auth/two-step/start", json={"password": OLD}).json()["key"]
    spare = c.post("/api/auth/two-step/confirm", json={"code": app_code(key, -1)}).json()["spare_codes"]
    return c, key, spare


def test_nothing_changes_until_a_code_is_confirmed(login):
    c = login()
    assert c.post("/api/auth/two-step/start", json={"password": "wrong"}).status_code == 403
    got = c.post("/api/auth/two-step/start", json={"password": OLD}).json()
    assert got["qr"].startswith("data:image/svg+xml") and enter()[1].status_code == 200
    assert c.post("/api/auth/two-step/confirm", json={"code": "000000"}).status_code == 422


def test_the_password_alone_is_no_longer_enough(two_step):
    _, key, _ = two_step
    r = enter()[1]
    assert r.status_code == 401 and r.json()["code_needed"] and "set-cookie" not in r.headers
    assert "code_needed" not in enter(password="wrong", code=app_code(key))[1].json()  # says nothing before the password is right
    code = app_code(key)
    assert enter(code=code)[1].status_code == 200
    assert enter(code=code)[1].status_code == 401  # someone who read it over a shoulder is too late


def test_a_spare_code_works_once(two_step):
    _, _, spare = two_step
    assert len(set(spare)) == 10 and enter(code=spare[0])[1].status_code == 200
    assert enter(code=spare[0])[1].status_code == 401 and enter(code=spare[1].upper())[1].status_code == 200


def test_codes_cannot_be_guessed(two_step):
    got = [enter(code=f"{n:06}")[1].status_code for n in range(8)]
    assert got == [401] * 7 + [429]  # eight in a quarter of an hour, and turning it on took one


def test_the_secret_is_unreadable_in_the_database(db, two_step):
    _, key, spare = two_step
    u = db.scalar(select(m.User))
    assert key not in u.mfa_secret and spare[0].replace("-", "") not in str(u.mfa_spare)


def test_turning_it_off_needs_both_and_an_admin_can_help(db, two_step, login):
    c, key, _ = two_step
    assert c.post("/api/auth/two-step/off", json={"password": OLD, "code": "000000"}).status_code == 403
    admin, uid = login("admin"), c.get("/api/auth/me").json()["id"]
    assert admin.post(f"/api/users/{uid}/two-step/off").status_code == 204
    assert not works(c) and enter()[1].status_code == 200


def test_it_can_be_required_of_managers(login, qualified, monkeypatch):
    monkeypatch.setattr(get_settings(), "mfa_required", True)
    boss, member = login("manager"), login("member")
    did = member.post("/api/drafts", json={"creator_id": qualified.id}).json()["id"]
    assert "two-step" in boss.post(f"/api/drafts/{did}/approve").json()["detail"]
    key = boss.post("/api/auth/two-step/start", json={"password": OLD}).json()["key"]
    boss.post("/api/auth/two-step/confirm", json={"code": app_code(key)})
    assert boss.post(f"/api/drafts/{did}/approve").status_code == 200


# --- The demo's shared accounts ---
def test_a_visitor_cannot_touch_how_the_demo_signs_in(db, monkeypatch):
    for k, v in (("demo_email", "viewer@example.com"), ("demo_roles", "admin"), ("email_mode", "simulated")):
        monkeypatch.setattr(get_settings(), k, v)
    db.add_all([m.User(email=f"{r}@example.com", name=r, role=r, password_hash="x") for r in ("viewer", "admin")])
    db.commit()
    for role in ("viewer", "admin"):
        c = TestClient(app)
        c.post(f"/api/auth/demo?role={role}")
        tries = [c.get("/api/auth/sessions"), c.delete("/api/auth/sessions"), c.post("/api/auth/password", json={"current": "x", "password": NEW}), c.post("/api/auth/two-step/start", json={"password": "x"}), c.post("/api/users/1/reset-link")]
        assert {r.status_code for r in tries} == {403}


# --- Limits ---
def test_limits_follow_the_person_in_every_setup(db, login, monkeypatch):
    c, other = login("member"), login("manager")
    codes = [c.post("/api/reports?period=daily").status_code for _ in range(11)]
    assert codes == [200] * 10 + [429] and other.post("/api/reports?period=daily").status_code == 200


def test_one_visitor_cannot_fill_the_server_with_copies(db, monkeypatch):
    for k, v in (("demo_email", "viewer@example.com"), ("demo_roles", "admin"), ("email_mode", "simulated")):
        monkeypatch.setattr(get_settings(), k, v)
    db.add_all([m.User(email=f"{r}@example.com", name=r, role=r, password_hash="x") for r in ("viewer", "admin")])
    db.commit()
    codes = [TestClient(app).post("/api/auth/demo?role=admin").status_code for _ in range(11)]
    assert codes == [200] * 10 + [429]
    assert db.scalar(select(func.count(m.Organization.id)), execution_options=EVERYONE) == 11


def test_a_demo_copy_gets_a_small_share_of_the_ai_calls(db, qualified, monkeypatch):
    from app.llm import provider
    s, calls = get_settings(), []
    for k, v in dict(llm_provider="openai", openai_api_key="x", llm_model="m", llm_demo_limit=2).items():
        monkeypatch.setattr(s, k, v)
    monkeypatch.setattr(provider, "_openai", lambda model, sys, user, schema, usage: calls.append(1) or schema(subject="s", body="b", english_subject="s", english_body="b"))
    from app.services import outreach
    db.get(m.Organization, db.info["org"]).kind = "demo"
    for _ in range(4):
        outreach.generate(db, qualified)
    assert len(calls) == 2


def test_a_short_limit_never_clears_a_long_one(db, monkeypatch):
    from app import security
    at = [1_800_000_000.0]
    monkeypatch.setattr(security.time, "time", lambda: at[0])
    for _ in range(5):
        security.shared_hits("login:x", 900)
    at[0] += 61
    security.shared_hits("page:x", 60)  # a fresh minute tidies up old counters
    assert security.shared_hits("login:x", 900) == 6
    at[0] += 3 * 86400
    security.shared_hits("page:x", 60)
    assert db.scalar(select(func.count(m.RateHit.key))) == 1  # really old ones do go
