"""Live answers for the helper: "how many writers did we research?", "French romance writers?", "what is waiting?"

What keeps it safe:
- A question is only turned into choices from the fixed lists below. Its words never reach the database as a command,
  and are never repeated in an answer.
- It can count writers, letters, answers, tasks, campaigns, questions and twins, and find a writer by full name.
  There is no code here for passwords, keys, settings, people of the team, addresses or the text of letters.
- It reads only, and only the workspace of the person who is signed in (see db.py). Nobody else gets a number.
- Questions about the inside are turned away before they get here (helper.INSIDE).

The numbers come from the same functions as the pages, so the helper and the screen always agree.
"""
import difflib
import re
from dataclasses import dataclass, field
from datetime import timedelta
from urllib.parse import urlencode

from sqlalchemy import String, cast, func, select
from sqlalchemy.orm import Session

from . import helper
from .models import Campaign, CommunityMessage, Creator, DuplicatePair, OutreachDraft, OutreachEvent, PipelineEvent, Task, now
from .normalise import COUNTRIES, GENRES, name_key
from .pipeline import ORDER
from .services import analytics

# --- The words it knows. Each maps to one fixed choice. ---
THINGS = {"writers": "writer writers author authors creator creators novelist novelists people lekhak lekhika log logo logon raitar raitars raitars", "letters": "letter letters draft drafts email emails mail mails message messages khat chitthi chitthiyan letar letars",
          "tasks": "task tasks todo todos kaam", "campaigns": "campaign campaigns", "questions": "question questions sawaal sawal community", "twins": "duplicate duplicates twins twin", "replies": "reply replies response responses jawab jawaab"}
STATES = {"researched": "researched research enriched studied", "approved": "approved approve approval manzoor aproov apruv approov aproova", "qualified": "chosen choose selected select picked qualified shortlisted chuna chune", "rejected": "rejected skipped declined skip reject",
          "contacted": "contacted", "replied": "replied answered", "interested": "interested", "meeting": "meeting meetings", "onboarded": "joined join onboarded onboarding active judne jude juda", "sent": "sent send sending bheje bheja bheji gaye gayi gaya",
          "waiting": "waiting pending left remaining baaki baki bache bacha open unread unanswered unapproved ready review", "overdue": "overdue late", "high": "best top"}
PLACES = {"FR": "french france", "DE": "german germany", "ES": "spain spanish", "MX": "mexican mexico", "AR": "argentina argentine argentinian", "CO": "colombia colombian", "CL": "chile chilean", "IT": "italy italian", "BR": "brazil brazilian",
          "AT": "austria austrian", "CH": "switzerland swiss", "BE": "belgium belgian", "CA": "canada canadian", "GB": "britain british uk england", "US": "usa america american"}
KINDS = {"romance": "romance romantic love", "thriller": "thriller thrillers suspense", "mystery": "mystery mysteries crime detective", "fantasy": "fantasy", "science_fiction": "scifi", "horror": "horror", "historical": "historical history", "young_adult": "teen", "drama": "drama", "literary": "literary"}
WHEN = {1: "today aaj aj", 7: "week hafte hafta weekly", 30: "month mahine mahina monthly"}
COUNT = "many much kitne kitna kitni kitno kitnon ketne ketna kitney count total ginti"
LOOK = "show list find see dikhao dikha dikhado batao bata give tell get which"
HERE = "here page screen yaha yahan"
NOT = "not nahi nhi ni without un yet never bina unresearched"
SMALL = """a an the is are am was were be been being of to in on at do does did i me my you your it its this that these those there and or for from with have has had how what we us our they them their any so far now right currently till until already
    all still just only please by who whom whose ones one some got get gets need needs want can has hai hain h ho ka ki ke ko se mein me ab abhi tak aur ya kya ye yeh yhe wo vo hue hua hui huye hue huwe gye gya gai ho chuke chuka chuki mile mila found real time live
    hamare humare apne mere mera bhai bro yaar list database workspace stories story genre books book high priority step stage added new total in progress done ones were written writing write country market wale wali wala kar kiya kiye diye karna karne rahe raha discovered up ne if""".split()
# Questions about how things work, and about other kinds of numbers, belong to the written answers.
OTHER = re.compile(r"\b(how (do|can|to|does|should|long|big)|why|kyu|kyun|kyo|kaise|kese|can i|could i|do i|should i|sakta|sakte|sakti|skte|skta|mean|means|matlab|minutes?|hours?|times?|time|ghante|der|samay|steps?|kinds?|types?|countries|genres|languages|roles?|pages?|follow|codes?|lines|legs|too many|what if|approves|delete|deleted|phone)\b|^(does|will|would|is|are) ")
AGENDA = re.compile(r"\b(do|waiting|pending|baaki|baki|karna|karu|karun|karoon|kru|krna|needs?|status|update|summary|overview|work|task|todo|new|naya)\b")
AGENDA_WORDS = set("""what whats which kya aaj aj ab abhi is any should i must do now today next first waiting pending baaki baki for me right here hai h karna karu karun karoon kru krna chahiye pehle sabse needs need my the to
    status update summary overview batao bata please dikhao show give of our work team workspace task todo on list new naya there bhai bro mujhe mera a current live real time tell""".split())
ABOUT = re.compile(r"\b(what|why|whats|kya|kyu|kyun|kis|kisliye|explain|samjhao|help)\b.*\b(this page|this screen|here|yaha|yahan|(is|ye|yeh|yhe) (page|screen))\b|\b(this|is|ye|yeh|yhe) (page|screen)\b.*\b(what|why|for|kya|kyu|kyun|kis|kaam|explain|samjhao|milega)\b|\b(yaha|yahan)\b.*\b(kya|kyu|milega)\b")
DONT = re.compile(r"\b(yesterday|kal|ago|since|last|pichle|pichhle|before|hour|year|saal)\b")

WORD: dict[str, tuple[str, object]] = {}
for group, table in (("thing", THINGS), ("state", STATES), ("place", PLACES), ("kind", KINDS), ("when", WHEN)):
    for choice, names in table.items():
        WORD.update({w: (group, choice) for w in names.split()})
for group, names in (("count", COUNT), ("look", LOOK), ("here", HERE), ("not", NOT)):
    WORD.update({w: (group, group) for w in names.split()})
LONG = [w for w in WORD if len(w) > 5]

PAGES = {  # what each page is for, when someone asks the helper "what is this page?"
    "creators": ("This is the list of all writers. Search or filter it, then press a name to see everything about that writer.", "Yeh saare writers ki list hai. Search ya filter karo, phir naam dabao aur us writer ki poori jaankari dekho."),
    "campaigns": ("A campaign is one saved search, like German thriller writers. Make one here and it finds writers for you.", "Campaign ek saved khoj hai, jaise German thriller writers. Yahan banao, aur yeh aapke liye writers dhoondhega."),
    "research": ("These writers still need a person to look at them. Check the facts, then say yes or no.", "In writers ko abhi kisi insaan ko dekhna hai. Facts check karo, phir haan ya na bolo."),
    "outreach": ("All letters are here: waiting, approved and sent. Read one, fix it, and a manager says yes.", "Saare letters yahan hain: baaki, approved aur bheje hue. Padho, theek karo, phir Manager haan bolta hai."),
    "conversations": ("Every talk with a writer is here. Read what they said and write back.", "Writers se hui saari baatein yahan hain. Unka jawab padho aur wapas likho."),
    "pipeline": ("A board that shows how far each writer has come, from found to joined.", "Yeh board dikhata hai ki har writer kahan tak pahuncha, milne se judne tak."),
    "community": ("Questions from writers who joined. Answer them here, so nobody is left waiting.", "Jude hue writers ke sawaal. Yahan jawab do, taaki koi intezaar na kare."),
    "tasks": ("Your to-do list. Do the late ones first, then press Done.", "Aapki kaam ki list. Pehle late wale kaam karo, phir Done dabao."),
    "analytics": ("Charts that show what works: how many writers were found, got a letter, answered and joined.", "Charts jo dikhate hain kya chal raha hai: kitne writers mile, kitnon ko letter gaya, kitnon ne jawab diya aur kitne jude."),
}
FIRST = {"creators": "writers", "pipeline": "writers", "research": "writers", "campaigns": "campaigns", "outreach": "letters", "letters": "letters", "conversations": "replies", "replies": "replies", "community": "questions", "tasks": "tasks", "find": "writers", "choose": "writers", "analytics": "writers", "overview": "writers"}

WRITERS = {  # state: (so far, at that step now)
    "researched": ("researched", "research hue"), "qualified": ("chosen", "chune gaye"), "approved": ("approved", "approve hue"), "contacted": ("sent a letter", "ko letter gaya"), "interested": ("interested", "interested hue"),
    "meeting": ("at a meeting or further", "meeting tak pahunche"), "onboarded": ("signed up", "jud gaye"), "rejected": ("skipped", "skip hue"),
}
SIGN_IN = {"en": "Sign in first. Then I can count that for you.", "hi": "Pehle sign in karo. Phir main gin kar bataunga."}
CANT = {"en": "I can't count that. Try one of these.", "hi": "Yeh main nahi gin sakta. Inmein se kuch poochho."}
TRY = {"en": ["How many writers are approved?", "How many letters are waiting?", "What is waiting for me?"], "hi": ["Kitne writers approve hue?", "Kitne letters baaki hain?", "Aaj kya karna hai?"]}
UNSURE = {"en": "I don't know every word you used, but here is what I can count. ", "hi": "Aapka har shabd mujhe samajh nahi aaya, par itna gin sakta hoon. "}
OPEN = {"en": "Show me", "hi": "Dikhao"}


@dataclass
class Wish:
    """A question, as choices from the lists above. Nothing else of it is kept."""
    job: str  # count | agenda | about | cant
    thing: str = "writers"
    states: list[str] = field(default_factory=list)
    place: str | None = None
    kind: str | None = None
    days: int | None = None
    no: bool = False
    unsure: bool = False
    counting: bool = True  # said "how many"


def read(question: str, page: str | None = None) -> Wish | None:
    """What is being asked, or None when this is not a question about numbers."""
    text = re.sub(r"[^a-z0-9 ]+", " ", helper.clean(question).replace("'", ""))
    text = " ".join(re.sub(r"(.)\1{2,}", r"\1\1", text).replace("science fiction", "scifi").replace("sci fi", "scifi").replace("young adult", "teen").replace("number of", "count").replace("todo list", "todo").replace("to do list", "todo").split())
    text = re.sub(r"\bho (gaye|gayi|gaya)\b", "", re.sub(r"\bis page\b", "this page", text)).strip()
    if page in PAGES and ABOUT.search(text) and not set(text.split()) & set(COUNT.split()):
        return Wish("about", page)
    if len(text.split()) > 1 and AGENDA.search(text) and set(text.split()) <= AGENDA_WORDS or text in ("status", "summary", "overview"):
        return Wish("agenda")
    if OTHER.search(re.sub(r"\b(this|is) (page|screen)\b", "here", text.replace("real time", "live"))):
        return None
    got: dict[str, list] = {}
    lost = 0
    for w in text.split():
        hit = WORD.get(w) or WORD.get(re.sub(r"(.)\1", r"\1", w))
        if not hit and w in SMALL:
            continue
        if not hit and len(w) > 4:
            near = difflib.get_close_matches(w, LONG, 1, 0.82)
            hit = WORD[near[0]] if near else None
        if hit:
            got.setdefault(hit[0], []).append(hit[1])
        else:
            lost += not w.isdigit()
    states = list(dict.fromkeys(got.get("state", [])))
    if "high" not in states and re.search(r"\bhigh( priority)?\b", text):
        states.append("high")
    things = list(dict.fromkeys(got.get("thing", [])))
    filters = bool(got.get("place") or got.get("kind"))
    counting, looking = "count" in got, "look" in got or text.startswith("who ")
    if not things and "here" in got and page in FIRST:
        things = [FIRST[page]]
    looking = looking and not lost and (states or filters) and "tasks" not in things
    if not (counting and (things or states or filters) or looking or ("when" in got and things or filters and things == ["writers"]) and not lost):
        return None
    if things and things[0] == "tasks" and len(things) > 1 and "kaam" in text:
        things = things[1:]
    thing = things[0] if things else "letters" if states == ["sent"] or page in ("letters", "outreach") and set(states) <= {"approved", "sent", "waiting", "rejected"} else FIRST.get(page or "", "writers") if states == ["waiting"] else "tasks" if states == ["overdue"] else "writers"
    if "replies" in things or thing == "writers" and "replied" in states:
        thing, states = "replies", [s for s in states if s in ("waiting", "interested")]
        if "interested" in states:
            thing = "writers"
    if thing == "writers" and states == ["sent"]:
        states = ["contacted"]
    days = got.get("when", [None])[0]
    wish = Wish("count", thing, states, got.get("place", [None])[0], got.get("kind", [None])[0], days, "not" in got, lost > 0, counting)
    return Wish("cant") if DONT.search(text) or not possible(wish) else wish


def possible(w: Wish) -> bool:
    """Better no number than a number for another question."""
    if (w.place or w.kind) and w.thing != "writers" or len(set(w.states)) > 3:
        return False
    if w.no and not (w.thing == "writers" and w.states == ["researched"] or w.thing == "replies" and not w.states or w.thing in ("letters", "tasks", "questions") and w.states in (["approved"], ["sent"], ["waiting"])):
        return False
    allowed = {"writers": {*WRITERS, "waiting", "high"}, "letters": {"waiting", "approved", "sent", "rejected"}, "tasks": {"waiting", "overdue"}, "campaigns": {"onboarded", "waiting"}, "questions": {"waiting"}, "twins": {"waiting"}, "replies": {"waiting"}}[w.thing]
    if not set(w.states) <= allowed:
        return False
    return not w.days or w.thing == "writers" and not w.no and not set(w.states) - {"researched", "qualified", "approved", "contacted", "interested", "meeting", "onboarded", "rejected"} or w.thing == "letters" and w.states == ["sent"]


def some(n: int, one: str, many: str | None = None) -> str:
    return f"{n:,} {one if n == 1 else many or one + 's'}"


def are(n: int) -> str:
    return "is" if n == 1 else "are"


def path(where: str, **query) -> str:
    query = {k: v for k, v in query.items() if v}
    return f"{where}?{urlencode(query)}" if query else where


def count_writers(db: Session, w: Wish, lang: str) -> tuple[list[str], str | None]:
    hi = lang == "hi"
    mine = [Creator.merged_into_id.is_(None)]
    if w.place:
        mine.append(Creator.country == w.place)
    if w.kind:
        mine.append(cast(Creator.genres, String).contains(f'"{w.kind}"'))
    which = {"country": w.place, "genre": w.kind}
    total = lambda *more: db.scalar(select(func.count(Creator.id)).where(*mine, *more))  # noqa: E731
    what = " ".join(x for x in (COUNTRIES[w.place][0] if w.place else "", w.kind.replace("_", " ") if w.kind else "") if x)
    group = (f"{what}: " if what else "")
    since = now() - timedelta(days=w.days) if w.days else None
    window = {1: ("In the last 24 hours: ", "Pichhle 24 ghante mein: "), 7: ("In the last 7 days: ", "Pichhle 7 din mein: "), 30: ("In the last 30 days: ", "Pichhle 30 din mein: ")}.get(w.days, ("", ""))[hi]
    said, link = [], path("/creators", **which)
    if not w.states:
        n = total(*([Creator.created_at >= since] if since else []))
        return [group + window + (f"{n:,} writers list mein hain." if hi else f"{some(n, 'writer')} {are(n)} in the list.")], link
    for s in w.states:
        if s == "waiting":
            n = total(Creator.stage == "researching", Creator.priority.in_(["high", "medium", "low"]))
            said.append(f"{n:,} writers ko chunna baaki hai." if hi else f"{some(n, 'writer')} {are(n)} waiting for a yes or a skip.")
            link = path("/choose", **which)
        elif s == "high":
            n = total(Creator.priority == "high")
            said.append(f"{n:,} writers sabse achhe match hain." if hi else f"{some(n, 'writer')} {are(n)} a top match.")
            link = path("/creators", **which, priority="high")
        elif s == "researched" and w.no:
            n = total(Creator.research_status != "enriched")
            said.append(f"{n:,} writers ki research baaki hai." if hi else f"{some(n, 'writer')} {are(n)} not researched yet.")
            link = path("/creators", **which, research="pending,failed")
        else:
            words = WRITERS[s][hi]
            if s == "researched":
                n = total(Creator.research_status == "enriched", *([Creator.enriched_at >= since] if since else []))
                here, link = n, path("/creators", **which, research="enriched")
            else:
                stages = ["onboarded", "active"] if s == "onboarded" else [s]
                here = total(Creator.stage.in_(stages))
                if s == "rejected" and not since:
                    n = here
                elif since:
                    n = total(Creator.id.in_(select(PipelineEvent.creator_id).where(PipelineEvent.to_stage.in_(stages), PipelineEvent.created_at >= since)))
                else:  # the same "so far" as on the Analytics page
                    r = analytics._reach()
                    n = db.scalar(select(func.count()).select_from(r).join(Creator, Creator.id == r.c.id).where(*mine, r.c.far >= ORDER[s]))
                link = path("/creators", **which, stage=",".join(stages))
            said.append(f"{n:,} writers {words}." if hi else f"{some(n, 'writer')} {'was' if n == 1 else 'were'} {words}{'' if since or s in ('researched', 'rejected') else ' so far'}.")
            if here != n and not since:
                said.append(f"Abhi {here:,} usi step par hain." if hi else f"{here:,} {are(here)} at that step now.")
    said[0] = group + window + said[0]
    return said, link if len(w.states) == 1 and not since else path("/creators", **which)


def count(db: Session, w: Wish, lang: str) -> tuple[list[str], str | None]:
    hi = lang == "hi"
    if w.thing == "writers":
        return count_writers(db, w, lang)
    if w.thing == "letters":
        by = dict(db.execute(select(OutreachDraft.status, func.count()).group_by(OutreachDraft.status)).all())
        states = (["waiting"] if w.no else w.states) or ["waiting", "approved", "sent"]
        said = []
        for s in states:
            if s == "sent":
                q = select(func.count(), func.count().filter(OutreachEvent.simulated)).where(OutreachEvent.event == "sent")
                n, practice = db.execute(q.where(OutreachEvent.created_at >= now() - timedelta(days=w.days)) if w.days else q).one()
                when = {1: ("in the last 24 hours", "pichhle 24 ghante mein"), 7: ("in the last 7 days", "pichhle 7 din mein"), 30: ("in the last 30 days", "pichhle 30 din mein")}.get(w.days, ("so far", "ab tak"))[hi]
                said.append(f"{when.capitalize()} {n:,} letters bheje gaye." if hi else f"{some(n, 'letter')} {'was' if n == 1 else 'were'} sent {when}.")
                if practice:
                    said.append(f"Inmein se {practice:,} sirf practice hain." if hi else "That was only practice." if practice == n == 1 else "All of them are practice." if practice == n else f"{practice:,} of them {are(practice)} practice.")
            elif s == "waiting":
                n = by.get("pending", 0)
                said.append(f"{n:,} letters haan ka intezaar kar rahe hain." if hi else f"{some(n, 'letter')} {are(n)} waiting for a yes.")
            elif s == "approved":
                n = by.get("approved", 0)
                said.append(f"{n:,} letters approve hain aur bhejne ke liye taiyaar hain." if hi else f"{some(n, 'letter')} {are(n)} approved and ready to send.")
            else:
                n = by.get("rejected", 0)
                said.append(f"{n:,} letters ko na mila." if hi else f"{some(n, 'letter')} got a no.")
        return said, "/letters" if states == ["waiting"] else "/outreach"
    if w.thing == "replies":
        at_home = analytics.home(db)
        wrote, practice = db.execute(select(func.count(func.distinct(OutreachEvent.creator_id)), func.count(func.distinct(OutreachEvent.creator_id)).filter(OutreachEvent.simulated)).where(OutreachEvent.event == "replied")).one()
        if w.no:
            r = analytics._reach()
            n = db.scalar(select(func.count()).select_from(r).where(r.c.far == ORDER["contacted"]))
            return [f"{n:,} writers ne abhi jawab nahi diya." if hi else f"{some(n, 'writer')} got a letter and did not answer yet."], "/creators?stage=contacted"
        n = at_home["replies"]
        said = [] if w.states else [f"{wrote:,} writers ne jawab diya." if hi else f"{some(wrote, 'writer')} wrote back."]
        said.append(f"{n:,} aapke jawab ka intezaar kar rahe hain." if hi else f"{some(n, 'writer')} {are(n)} waiting for your answer.")
        if practice and not w.states:
            said.append("Practice wale jawab bhi gine hain." if hi else "Practice answers are counted too.")
        return said, "/replies"
    if w.thing == "tasks":
        n, late = db.execute(select(func.count(), func.count().filter(Task.due_at < now())).select_from(Task).where(Task.status == "open")).one()
        if w.states == ["overdue"]:
            return [f"{late:,} kaam late hain." if hi else f"{some(late, 'task')} {are(late)} late."], "/tasks"
        return [f"{n:,} kaam baaki hain, {late:,} late hain." if hi else f"{some(n, 'task')} {are(n)} open. {late:,} {are(late)} late."], "/tasks"
    if w.thing == "campaigns":
        n, on = db.execute(select(func.count(), func.count().filter(Campaign.status == "active")).select_from(Campaign)).one()
        return [f"{n:,} campaigns hain, {on:,} chalu hain." if hi else f"There {are(n)} {some(n, 'campaign')}. {on:,} {are(on)} active."], "/campaigns"
    if w.thing == "questions":
        n = db.scalar(select(func.count(CommunityMessage.id)).where(CommunityMessage.status == "open"))
        return [f"{n:,} sawaal jawab ka intezaar kar rahe hain." if hi else f"{some(n, 'question')} {are(n)} waiting for an answer."], "/community"
    n = db.scalar(select(func.count(DuplicatePair.id)).where(DuplicatePair.status == "open"))
    return [f"{n:,} jode ek hi writer ho sakte hain." if hi else f"{some(n, 'pair')} may be the same writer twice."], "/research"


def agenda(db: Session, lang: str) -> tuple[list[str], str | None]:
    """What to do now, most useful first."""
    h, hi = analytics.home(db), lang == "hi"
    late = db.scalar(select(func.count(Task.id)).where(Task.status == "open", Task.due_at < now()))
    rows = [(h["replies"], "/replies", ("writer to answer", "writers to answer"), "writers ko jawab dena"), (h["drafts"], "/letters", ("letter to read", "letters to read"), "letters padhna"),
            (h["waiting"], "/choose", ("writer to choose", "writers to choose"), "writers chunna"), (late, "/tasks", ("late task", "late tasks"), "late kaam")]
    rows = [r for r in rows if r[0]]
    if not rows:
        return ["Abhi kuch baaki nahi. Naye writers dhoondho." if hi else "Nothing is waiting. Go and find new writers."], "/find"
    return ["Aapke liye: " + ", ".join(f"{n:,} {t}" for n, _, _, t in rows) + "." if hi else "Waiting for you: " + ", ".join(some(n, *e) for n, _, e, _ in rows) + "."], rows[0][1]


STEP = {"discovered": ("found", "mile"), "researching": ("waiting for a yes or a skip", "chunna baaki"), "qualified": ("chosen", "chune gaye"), "approved": ("letter approved", "letter approve"), "contacted": ("letter sent", "letter gaya"), "replied": ("wrote back", "jawab aaya"),
        "interested": ("interested", "interested"), "meeting": ("meeting", "meeting"), "onboarding": ("joining", "jud rahe hain"), "onboarded": ("joined", "jud gaye"), "active": ("joined", "jud gaye"), "rejected": ("skipped", "skip")}


def by_name(db: Session, question: str, lang: str) -> dict | None:
    """A writer whose full name is in the question. Two words at least, so an everyday word is never taken for a name."""
    row = re.findall(r"[^\W_]+", question.replace("'s ", " ").replace("’s ", " "))[:40]
    keys = {name_key(" ".join(row[i:i + n])) for n in (2, 3, 4) for i in range(len(row) - n + 1)}
    hits = db.execute(select(Creator.id, Creator.name, Creator.stage, Creator.suppressed, Creator.name_key).where(Creator.merged_into_id.is_(None), Creator.name_key.in_(keys)).order_by(Creator.id).limit(4)).all() if keys else []
    if not hits:
        return None
    hi, c = lang == "hi", max(hits, key=lambda h: len(h.name_key))
    if len(hits) > 1 and len({h.name_key for h in hits}) == 1:
        return {"answer": "Is naam ke ek se zyada writers hain." if hi else "More than one writer has this name.", "more": [], "go": {"label": OPEN[lang], "href": path("/creators", q=c.name)}}
    said = f"{c.name}: abhi ka step, {STEP[c.stage][1]}." if hi else f"{c.name}: the step now is {STEP[c.stage][0]}."
    if c.suppressed:
        said += " Inhe letter nahi bhejna hai." if hi else " They asked for no letters."
    return {"answer": said, "more": [], "go": {"label": OPEN[lang], "href": f"/creators/{c.id}"}}


def ask(question: str, page: str | None, db: Session | None) -> dict | None:
    """A live answer, or None when the written answers should speak. Without `db` nobody is signed in."""
    text = helper.clean(question)
    if helper.INSIDE.search(text):
        return None
    lang, w = helper.language(question), read(question, page)
    if w and w.job == "about":
        return {"answer": PAGES[w.thing][lang == "hi"], "more": TRY[lang][:2] if db else []}
    if db is None:
        if not w or w.job != "count" or not w.counting or w.thing == "writers" and not (w.states or w.place or w.kind):
            return None
        return {"answer": SIGN_IN[lang], "more": ["How do I sign in?"]}
    if found := by_name(db, question, lang):
        return found
    if not w:
        return None
    if w.job == "cant":
        return {"answer": CANT[lang], "more": TRY[lang]}
    said, href = agenda(db, lang) if w.job == "agenda" else count(db, w, lang)
    return {"answer": (UNSURE[lang] if w.unsure else "") + " ".join(said), "more": [], "go": {"label": OPEN[lang], "href": href}}
