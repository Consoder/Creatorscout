"""Loads the demo: real public author records, plus made-up authors who carry all the simulated outreach.

Real authors stop at a draft waiting for review. Nobody real is ever shown as contacted, replying or joining.

    python -m app.seed            # refuses if the database already has creators
    DEMO_PASSWORD=... python -m app.seed

No network and no language model are used, so the result is the same each time.
"""
import json
import os
import secrets
from datetime import timedelta
from pathlib import Path

from sqlalchemy import func, select, update

from .config import get_settings
from .db import EVERYONE, SessionLocal, enter
from .discovery.base import AuthorRecord, Fact, WorkRecord
from .models import (Campaign, CommunityMembership, Conversation, Creator, Delivery, Job, OutreachDraft, OutreachEvent, PipelineEvent, User, now)
from .normalise import COUNTRIES, LANGUAGES, name_key
from .pipeline import move
from .security import hash_password
from .services import analytics, community, creators, outreach
from .workspace import create, first_team

DATA = Path(__file__).parent.parent / "data" / "demo_authors.json"
ENGLISH = {
    "Merci pour votre message. Oui, avec plaisir, le format m'intéresse.": "Thank you for your message. Yes, with pleasure, the format interests me.",
    "Pouvez-vous m'envoyer plus d'informations sur le fonctionnement ?": "Could you send me more information about how it works?",
    "Volontiers. Un rendez-vous la semaine prochaine me conviendrait.": "Gladly. A meeting next week would suit me.",
    "Non merci, je ne suis pas disponible pour ce type de projet.": "No thank you, I am not available for this kind of project.",
    "Merci de ne plus me contacter.": "Please do not contact me again.",
    "Cela m'intéresse, parlons-en.": "I am interested, let's talk about it.",
    "Vielen Dank, das klingt spannend. Ich bin interessiert.": "Thank you very much, that sounds exciting. I am interested.",
    "Könnten Sie mir mehr Informationen schicken?": "Could you send me more information?",
    "Kein Interesse, danke.": "Not interested, thank you.",
    "Gracias, me interesa conocer más.": "Thank you, I am interested in learning more.",
    "¿Cómo funciona exactamente?": "How does it work exactly?",
}
REPLIES = {
    "fr": ["Merci pour votre message. Oui, avec plaisir, le format m'intéresse.", "Pouvez-vous m'envoyer plus d'informations sur le fonctionnement ?", "Volontiers. Un rendez-vous la semaine prochaine me conviendrait.",
           "Non merci, je ne suis pas disponible pour ce type de projet.", "Merci de ne plus me contacter.", "Cela m'intéresse, parlons-en."],
    "de": ["Vielen Dank, das klingt spannend. Ich bin interessiert.", "Könnten Sie mir mehr Informationen schicken?", "Kein Interesse, danke."],
    "es": ["Gracias, me interesa conocer más.", "¿Cómo funciona exactamente?"],
}
FICTIONAL = {  # invented names and titles, sourced to example.com
    "fr": ("Élodie Marchenoir|Bastien Corvalle|Maëlle Trévigne|Octave Lormeuil|Ysaline Dufresnoy|Corentin Vauquelaire|Solène Aubrepierre|Thibaut Ravignant|Clémence Orsevaux|Aurèle Montcendre|Lisandre Kerbriac|Mathurin Delespine|Oriane Valcourbe|Gaspard Nerincourt|Héloïse Brévanes|Léandre Fontargent",
           "La Cité des brumes|Le Serment d'hiver|Les Jardins de verre", "tome", "Romance|Fantasy"),
    "de": ("Jorinde Falkenrath|Lennart Brausewitz|Maren Tannhöver|Korbinian Ellerstedt|Svea Rautenfeld|Thore Winterhagen|Annika Grauwald|Henrik Moosleitner|Friederike Sandhoven",
           "Nebelgrenze|Das stille Archiv|Kaltes Ufer", "Band", "Thriller|Fantasy"),
    "es": ("Itzel Montebravo|Darío Valdespina|Ximena Arcoverde|Leandro Quirosa|Renata Solórzabal|Emiliano Tresguerra|Abril Cienfuentes",
           "La casa del eco|Ciudad sin sombra|El último faro", "tomo", "Fantasy|Mystery"),
}
COMMUNITY = [
    (30, "I am struggling to plan the next 20 episodes of my fantasy series. How do others outline a long arc?"), (52, "When is the next payment date for episode bonuses?"),
    (9, "Just finished recording chapter one today. Very happy with how it came out!"), (5, "How do I upload a corrected version of an episode?"), (70, "It would be great to have a weekly feedback thread."),
]


def record(d: dict) -> AuthorRecord:
    return AuthorRecord(**{**d, "works": [WorkRecord(**w) for w in d["works"]], "facts": [Fact(**f) for f in d["facts"]]})


def fictional(country: str, language: str) -> list[AuthorRecord]:
    names, titles, vol, genres = (x.split("|") if "|" in x else x for x in FICTIONAL[language])
    out = []
    for i, name in enumerate(names):
        url = f"https://example.com/fictional-author/{language}-{i + 1}"
        r = AuthorRecord(name=name, source="demo", url=url, country=country, languages=[language], genres=[genres[i % 2].lower()], occupations=["novelist"],
                         description="Fictional author made up for this demo", website=url if i % 3 else None)
        r.works = [WorkRecord(title=f"{titles[(i + n // 3) % 3]}, {vol} {n % 3 + 1}", url=url, year=2025 - n, languages=[language], subjects=[genres[i % 2]]) for n in range(3 + i % 4)]
        for f, v in (("country", COUNTRIES[country][0]), ("language", LANGUAGES[language][0]), ("genre", r.genres[0]), ("description", r.description), ("website", r.website)):
            r.fact(f, v)
        out.append(r)
    return out


def main(per_campaign: int | None = None):
    get_settings().llm_daily_limit = 0  # templates only
    password = os.environ.get("DEMO_PASSWORD") or secrets.token_urlsafe(12)
    with SessionLocal() as db:
        if db.scalar(select(func.count(Creator.id)), execution_options=EVERYONE):
            raise SystemExit("This database already has creators. Seed an empty one")
        enter(db, first_team(db) or create(db, "CreatorScout demo").id)
        start = now()
        team = [("admin@example.com", "Asha Rao", "admin"), ("manager@example.com", "Leon Brandt", "manager"), ("member@example.com", "Inés Vidal", "member"), ("viewer@example.com", "Guest Viewer", "viewer")]
        for email, name, role in team:
            if not db.scalar(select(User.id).where(User.email == email)):
                db.add(User(email=email, name=name, role=role, password_hash=hash_password(password)))
        db.flush()
        manager = db.scalar(select(User.id).where(User.role == "manager"))

        def stamp(c: Creator, at, simulated=True):
            """Backdate what the last step created."""
            for m in (PipelineEvent, OutreachDraft, Delivery, OutreachEvent, Conversation):
                values = {"created_at": at}
                if simulated and m not in (OutreachDraft, Delivery):
                    values["simulated"] = True
                db.execute(update(m).where(m.creator_id == c.id, m.created_at >= start).values(**values))
            db.flush()
            db.expire_all()

        contacted = 0
        for n, plan in enumerate(json.loads(DATA.read_text("utf-8"))):
            camp = Campaign(name=plan["name"], countries=[plan["country"]], languages=[plan["language"]], genres=plan["genres"], sources=["wikidata", "openlibrary"],
                            discovery_limit=plan["limit"], status="active", created_by=manager, created_at=start - timedelta(days=24 - n * 4))
            db.add(camp)
            db.flush()
            people, new = [], 0
            for i, items in enumerate(plan["authors"][:per_campaign]):
                c, created = creators.ingest(db, record(items[0]), camp)
                for extra in items[1:]:
                    creators.apply_record(db, c, record(extra))
                if created:
                    new += 1
                    found = start - timedelta(days=23 - n * 4 - i % 5, hours=i % 7)
                    creators.enrich(db, c, fetch=False)
                    stamp(c, found, simulated=False)
                    c.created_at = found
                    people.append(c)
            db.add(Job(kind="discover", campaign_id=camp.id, status="done", progress=2, total=2, result={"created": new, "matched": len(plan["authors"][:per_campaign]) - new, "sources": {}}, created_at=camp.created_at, finished_at=camp.created_at))
            db.commit()

            lang, replies = plan["language"], REPLIES[plan["language"]]
            best = sorted((c for c in people if c.priority in ("high", "medium")), key=lambda c: (-c.fit_score, c.id))[:{0: 14, 1: 7, 2: 5}[n]]
            for k, c in enumerate(best):  # real authors: reviewed and drafted, never contacted
                at = start - timedelta(days=5, hours=k + n)
                move(db, c, "qualified", actor_id=manager, reason="Simulated review for the demo")
                if k % 2 == 0:
                    outreach.generate(db, c, language=lang)
                stamp(c, at)

            sent = answered = 0
            for k, r in enumerate(fictional(plan["country"], lang)):
                c, _ = creators.ingest(db, r, camp)
                creators.enrich(db, c, fetch=False)
                found = start - timedelta(days=20 - n * 3 - k % 4, hours=k)
                stamp(c, found)
                c.created_at = found
                at = found + timedelta(days=3)
                move(db, c, "qualified", actor_id=manager, reason="Simulated review for the demo")
                stamp(c, at)
                d = outreach.generate(db, c, language=lang, variant=("work_led", "genre_led")[k % 2])
                stamp(c, at + timedelta(hours=1))
                if k % 5 == 4:
                    continue  # waiting for approval
                outreach.approve(db, d, manager)
                stamp(c, at + timedelta(hours=6))
                outreach.send(db, d, manager)
                stamp(c, at + timedelta(days=1))
                contacted, sent = contacted + 1, sent + 1
                if sent % 2 and answered < len(replies):
                    outreach.record_reply(db, c, replies[answered], simulated=True, actor_id=manager).english = ENGLISH[replies[answered]]
                    answered += 1
                    stamp(c, at + timedelta(days=2, hours=5 * (k % 4)))
                    if c.stage == "interested" and answered in (1, 6):
                        for h, s in enumerate(["meeting", "onboarding", "onboarded"]):
                            move(db, c, s, actor_id=manager, reason="Simulated for the demo")
                            stamp(c, at + timedelta(days=3 + h, hours=7 * n + k))
                        db.add(CommunityMembership(creator_id=c.id, platform="discord", handle=name_key(c.name).replace(" ", "_"), community="Demo server"))
            db.commit()

        handles = list(db.scalars(select(CommunityMembership.handle).order_by(CommunityMembership.id)))
        for i, (hours, body) in enumerate(COMMUNITY):
            community.ingest_message(db, platform="discord", external_id=f"demo-{i}", handle=handles[i % len(handles)], channel="#writers-room", body=body, posted_at=start - timedelta(hours=hours), simulated=True)
        community.alert_unanswered(db)
        outreach.queue_followups(db)
        analytics.build_report(db, "weekly")
        analytics.build_report(db, "daily")
        db.commit()
        print(f"Loaded {db.scalar(select(func.count(Creator.id)))} creators and {contacted} simulated messages.")
        print("Sign in as " + ", ".join(t[0] for t in team) + f"\nPassword: {password}")


if __name__ == "__main__":
    main()
