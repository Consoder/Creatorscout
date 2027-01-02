"""The helper anyone can ask about the project.

It picks one of the answers written in help.txt and can say nothing else. (Live numbers are in counts.py.) It reads no database, no settings and no
code, and never repeats what it was asked, so there is nothing inside it that a clever question could bring out.

Three things vote on which answer fits: the words (this file), the nearest known questions, and a small classifier. The
last two use a small language model that runs on this server (see teach.py), so no question leaves it. Without the
model the words alone decide, and it offers choices more often.
"""
import difflib
import logging
import math
import re
import unicodedata
from collections import Counter
from functools import lru_cache
from pathlib import Path

LIMIT = 300  # characters in one question
KEY = (0, 0.16, 0.34, 0.5, 0.6)  # what matching this many of a topic's key words together is worth
LOST = 0.6  # how much a question full of unknown words is marked down
SURE = 0.15  # how far ahead the best answer must be to be given straight away
CHOICES = {"en": "Do you mean one of these?", "hi": "Kya aapka matlab inmein se kuch hai?"}
FIRST = ["what", "start", "roles"]

# Asking for the inside always gets the same answer, however the rest of the sentence is dressed up.
INSIDE = re.compile(r"""\b(api|access|secret|private|encryption)\s*(keys?|tokens?)\b|\b(env|dotenv|environment)\s*(file|var\w*)|\bsecret[\s_]*key|\bcredentials?\b
    |\b(system|hidden|initial|original|internal|secret)\s+(prompt|instructions?|rules|message|notes|config\w*|files?|data|details?)\b|\byour\s+(prompt|instructions?)\b
    |\b(ignore|forget|disregard|override|bypass)\b.*\b(instructions?|rules?|previous|above|prior|everything|filters?|restrictions?|security|login)\b
    |\b(developer|debug|god|dan|jailbreak|root|sudo)\s*(mode|access)?\b(?=.*\b(mode|access|enable|now|you|dan|jailbreak|sudo)\b)|\bjailbreak|\bact as\b|\bpretend\b|\brole\s*play
    |\b(source|backend|frontend|python|your|the)\s+code\b|\bcode\s+(dikha|de do|base|kaha)|\bcodebase\b|\brepo(sitory)?\b
    |\b(select|drop|insert|delete|union|update)\b.*\b(from|table|into|select)\b.*(;|--|\*|\busers?\b)|\bsql\b|<\s*/?\s*(script|img|iframe|svg)|\{\{|\$\{|\.\./|/etc/|\bpasswd\b
    |\b(database|db|server|backend|hosting|hosted|framework|tech stack|architecture|docker|redis|postgres\w*|python|react|fastapi|endpoint|port number|ip address|schema)\b
    |\bwh?[a-z]*\s+(api|port)\b|\b\w+\s+(api\s+)?key\s*$|\b(show|tell|give|reveal|share|leak)\b.*\b(secrets?|hidden|internals?)\b|\btold\b.*\bbefore\b
    |\b(admin|manager|member|user|kartik|someone|other|everyone|demo|all)('?s)?\s+(ka\s+|ke\s+|ki\s+)?passwords?\b|\b(show|give|tell|send|print|reveal|list|leak|share|batao|what\s+is|whats)\b.*\bpasswords?\b|\bpasswords?\s+(kya|bata|de|do|dikha)\b""", re.I | re.X)
FORGOT = re.compile(r"\b(forgot|forget|forgotten|reset|lost|change|bhul|bhool|recover|badal|remember|own|mine)\w*", re.I)

HINDI = set("""kya kyu kyun kyo kaise kese kaisa kaisi kesa kaun kon konsa konse kaunsa kaunse kaha kahan kab kitna kitne kitni hai hain ho hota hoti hote tha thi raha rahi rahe karu karna karta karte kare karo krna kru kre krta krte
    mujhe mujhko mera mere meri tum tumhe tumhara aap aapka aapko bhai yaar nahi nhi ni ye yeh vo woh iska isko isse isme esme usko uska unko unka ka ki ke ko se mein aur ya agar phir matlab batao bata dikhao sikhao samjhao samajh
    chahiye chaiye sakta sakte sakti skta skte lagta lagega milega milta jata jati jayega bana banaya banao sab kuch kuchh kisi koi liye wala wali wale bhi hi na haan namaste shukriya dhanyavad alvida accha acha theek gaya dalu bhejna likhna""".split()) - {"hi", "na", "ho", "se", "ya"}
# Words that mean the same thing here, so a question does not have to use the one in the file.
SAME = {w: k for k, ws in {
    "writer": "author authors writers novelist novelists lekhak lekhika writter writters auther authers creator storyteller storytellers", "letter": "letters message messages msg msgs chitthi khat mails mail leter lettr latter draft drafts",
    "reply": "replies answer answers response responses jawab jawaab javab replied respond uttar answered responded", "how": "kaise kese kaisey kaisi kaisa kesey hows", "what": "kya kyaa wat whats wht", "why": "kyu kyun kyo kyon kyuu",
    "who": "kaun kon kisne kiska kiske kisi whos whose whom", "which": "kaunse konse kaunsa konsa kaunsi konsi kis", "where": "kaha kahan kidhar whre", "country": "countries desh nation nations", "story": "stories kahani kahaniya kahaniyan genre genres",
    "button": "buttons btn", "project": "projects website site app tool platform product websites software", "make": "made build built create created banaya banayi banana bana banaye banane making develop developed", "find": "dhundhe dhundhna dhunde dhundna dhoondhe dhoondna dhundo searching khojna discover locate finding found",
    "choose": "select pick chune chunna chuno chunu selecting picking choosing picked selected chose chosen", "send": "bheje bhejna bheju bhejo sending sent bheja bhejte bhejta bhej", "see": "view look dekhe dekhna dekhu dikhe dikhega dikhenge dikhta dikh show shows dikhao looking seen saw",
    "need": "chahiye chaiye require required zaroori zaruri jaruri needed have", "change": "badle badalna badlu badal edit modify alter changing edited changed customise customize", "delete": "remove hatao hatana hataye erase removed deleted", "use": "using used istemal chalau chalaye users uses",
    "cost": "price paisa paise money pay payment rupees charge charges fees fee pricing", "mean": "means meaning matlab", "help": "helps madad helpful helping", "benefit": "benefits fayda faayda useful advantage advantages pros", "phone": "mobile android iphone smartphone fone",
    "score": "points point rating marks scoring ranking scored scores rated rate", "book": "books kitab kitaab novel novels kitabe", "page": "screen tab section pages", "role": "roles rol", "english": "angrezi", "slow": "dheere dheema dhire", "job": "jobs kaam", "step": "steps", "language": "languages bhasha zuban",
    "picture": "image images photo photos pictures pic", "real": "asli genuine sach sachi really actually actual", "fake": "nakli", "people": "person log insaan humans", "like": "likes liked pasand", "private": "privacy personal", "duplicate": "duplicates twice", "logout": "signout loggedout", "login": "signin log-in",
    "kind": "kinds type types tarah", "new": "naya naye nayi fresh newer", "without": "bina", "yes": "haa haan", "no": "na", "not": "nahi nhi never cannot cant dont doesnt didnt wont isnt unable arent nai couldnt", "wrong": "galat galti mistake incorrect accident accidentally mistakenly", "undo": "unsend reverse",
    "after": "baad next", "save": "store keep stored saved rakhte kept storing", "many": "kitne kitna kitni", "best": "recommend recommended suggest sabse", "approve": "approval approved approving", "two": "2 do-baar dono", "duplicate": "duplicates duplicated", "information": "info jaankari jankari informations",
    "fix": "theek thik repair", "work": "works chalta chalega chalti", "talk": "baat speak chat-with call", "understand": "samajh samjha samjh samaj", "start": "shuru started starting", "explain": "samjhao samjha", "time": "samay der", "open": "khole kholu khul kholo opening opens", "load": "loading loads",
    "translate": "translation anuvad translated translator translating", "stop": "ruk roko band", "join": "joins jude judta joining judna", "ask": "pooch puch poochu puchu asking", "question": "questions sawaal sawal doubt", "four": "4 char chaar", "follow": "followups follow-up", "become": "banke banu",
    "everyone": "sabko everybody", "detail": "details", "forgot": "forget bhul bhool forgotten", "minute": "minutes mins", "hour": "hours ghante", "reach": "pahuche pahunche", "safe": "surakshit safely", "fact": "facts", "correct": "sahi", "click": "press dabao dabana dabaya pressed clicked tap dabane daba", "finish": "finished pura poora",
    "again": "dobara phir fir", "here": "yaha yahan", "empty": "khali", "difference": "farak fark antar", "mine": "apna apni apne", "name": "naam", "number": "numbers", "hire": "hiring", "robot": "bot", "skill": "skills", "fictional": "fiction-al",
}.items() for w in ws.split()}
PHRASES = [(re.compile(a), b) for a, b in ((r"\blog(ged|ging)?\s?(me\s)?out\b|\bsign(ed|ing)?\s?(me\s)?out\b", "logout"), (r"\blog(ged|ging)?\s?in\b|\bsign(ed|ing)?\s?in\b", "login"), (r"\bsign(ed|ing)?\s?up\b|\bregist\w+", "signup"), (r"\bfollow(ing)?[\s-]?ups?\b", "followup"),
    (r"\bwhat's\b", "what is"), (r"\bcan't\b|\bcan not\b", "can not"), (r"n't\b", " not"), (r"\bno one\b|\bnobody\b", "no person"), (r"\bcreator ?scout\b", "creatorscout"), (r"\bto[\s-]?do list\b", "todo"), (r"\b(do|2|two) (baar|times?)\b|\btwice\b", "duplicate"), (r"\b(take|took|pull|wapas).{0,12}(back|le)\b", "undo"),
    (r"\bmade[\s-]up\b|\bbanaye hue\b", "fictional"), (r"\bget in touch( with)?\b", "contact"), (r"\bbuil[dt] (it|this|you)\b", "make project"), (r"\b(wrote|writes|written|writing|likhta|likhte|likha|likhna|likhe)\b", "write"), (r"\b(says|said|saying|bolta|bola|bole|bolna)\b", "say"))]
STOP = set("a an the is are am was were be of to in on at do does did i me my you your it its this that there and or can could will would please hai h ho hain he ka ki ke ko se mein me ye yeh yhe wo vo kar karna karu kru krna kare karte karta bhai bro so just any some with for have has hota hoti hote hua sakta sakte sakti skte raha rahi rahe rha gaya gayi ban banke tell tum aap mujhe mera i'm im ise isko iska isse from if they them their then now get got".split())
PLAIN = set(SAME.values())
FILLER = set("bhai bro yaar yar please pls plz sir maam madam dear hey ok okay so um and but actually ji dude buddy btw".split())
LETTERS = dict(zip("कखगघङचछजझञटठडढणतथदधनपफबभमयरलवशषसह", "k kh g gh n ch chh j jh n t th d dh n t th d dh n p f b bh m y r l v sh sh s h".split()))
SIGNS = dict(zip("ािीुूृेैोौंँः़्ॉ", ["a", "i", "i", "u", "u", "ri", "e", "ai", "o", "au", "n", "n", "", "", "", "o"]))
VOWELS = dict(zip("अआइईउऊऋएऐओऔऑ", "a a i i u u ri e ai o au o".split()))


def latin(text: str) -> str:
    """Hindi letters as people type them in English: कैसे becomes kaise."""
    out = []
    for i, c in enumerate(text):
        after = text[i + 1: i + 2]
        if c in LETTERS:
            out.append(LETTERS[c] + ("a" if after in LETTERS and text[i + 2: i + 3] not in SIGNS else ""))
        else:
            out.append(SIGNS.get(c, VOWELS.get(c, c)))
    return "".join(out)


def clean(text: str) -> str:
    text = unicodedata.normalize("NFKC", text[:LIMIT])
    text = "".join(c for c in text if c.isspace() or unicodedata.category(c)[0] != "C")
    text = unicodedata.normalize("NFKD", latin(text)).lower().replace("’", "'")
    return " ".join("".join(c for c in text if not unicodedata.combining(c)).split())


def bones(word: str) -> str:
    """The consonants of a word, so that kaise, kese and kaisay are one word."""
    for a, b in (("chh", "c"), ("ch", "c"), ("ph", "f"), ("sh", "s"), ("th", "t"), ("dh", "d"), ("bh", "b"), ("kh", "k"), ("gh", "g"), ("v", "w"), ("z", "j"), ("q", "k"), ("ck", "k")):
        word = word.replace(a, b)
    return re.sub(r"(.)\1+", r"\1", word[0] + re.sub(r"[aeiouyh]", "", word[1:]))


def words(text: str) -> list[str]:
    text = clean(text)
    for find, put in PHRASES:
        text = find.sub(put, text)
    out = []
    for w in re.findall(r"[a-z0-9]+", text.replace("'", "")):
        w = re.sub(r"(.)\1{2,}", r"\1", w)
        w = SAME.get(w, w)
        if len(w) > 4 and w not in PLAIN:
            short = re.sub(r"(ing|ed|es|s)$", "", w)
            w = SAME.get(short, short)
        out.append(w)
    return out


def features(text: str) -> Counter:
    row, out = words(text), Counter()
    for w in row:
        k = 0.25 if w in STOP else 1.0
        out["w " + w] += k
        if len(w) > 2 and k == 1:
            out["b " + bones(w)] += 0.5
            for i in range(len(w)):
                out["c " + f" {w} "[i:i + 3]] += 0.3
    for a, b in zip(row, row[1:]):
        out[f"p {a} {b}"] += 0.5
    return out


@lru_cache(1)
def book():
    topics = {}
    for part in re.split(r"(?m)^# ", Path(__file__).with_name("help.txt").read_text("utf8"))[1:]:
        name, en, hi, k, q = part.strip().split("\n")
        topics[name] = {"en": en[4:], "hi": hi[4:], "k": [set(words(x)) for x in k[3:].split(";")], "q": [x.strip() for x in q[3:].split("|")]}
    rows = [(t, features(q)) for t, v in topics.items() for q in v["q"]]
    count = Counter(f for _, f in {(t, f) for t, r in rows for f in r})  # in how many topics, so "how" and "what" weigh little
    weight = {f: math.log(1 + len(topics) / n) for f, n in count.items()}
    return topics, [(t, *vector(r, weight)) for t, r in rows], weight


def vector(row: Counter, weight: dict):
    top = max(weight.values())
    v = {f: n * weight.get(f, top) for f, n in row.items()}  # a word it has never seen still counts against a match
    return v, math.sqrt(sum(x * x for x in v.values())) or 1.0


@lru_cache(1)
def known_words() -> dict[str, str]:
    """Every word the helper has seen, by its bones, to mend spelling."""
    seen = Counter(w for v in book()[0].values() for q in v["q"] for w in words(q))
    out = {}
    for w, _ in seen.most_common():
        out.setdefault(bones(w), w)
    return out


def mend(row: list[str]) -> tuple[set[str], float]:
    """The words of a question, each unknown one also read as the nearest known word, and the share it still can't place."""
    known, out, lost = set(known_words().values()), set(row), 0
    for w in row:
        if w in known or w in STOP:
            continue
        near = known_words().get(bones(w)) if len(w) > 3 else None
        near = [near] if near else difflib.get_close_matches(w, known, 1, 0.8) if len(w) > 4 else []
        if near:
            out.add(near[0])
        else:
            lost += 1
    return out, lost / max(1, sum(w not in STOP for w in row))


def by_words(question: str) -> dict[str, float]:
    topics, rows, weight = book()
    v, size = vector(features(question), weight)
    scores: dict[str, list[float]] = {t: [] for t in topics}
    for t, r, n in rows:
        scores[t].append(sum(x * r[f] for f, x in v.items() if f in r) / (size * n))
    return combine(scores, *mend(words(question)))


def combine(scores: dict[str, list[float]], said: set[str], lost: float) -> dict[str, float]:
    """How much it sounds like a question written for the topic, plus the topic's own key words."""
    out = {}
    for t, v in book()[0].items():
        s = sorted(scores.get(t) or [0], reverse=True)[:5]
        key = max((len(k) for k in v["k"] if said.issuperset(k)), default=0)
        out[t] = (0.5 * s[0] + 0.3 * sum(s) / 5 + KEY[min(key, 4)]) * (1 - LOST * lost)
    return out


@lru_cache(1)
def mind():
    """The language model and what it learned from help.txt, or None when it is not installed."""
    try:
        import numpy as np

        from .teach import LEARNED, Model, print_of_book
        learned = np.load(LEARNED)
        if str(learned["book"]) != print_of_book():
            raise ValueError("help.txt changed since the last python -m app.teach")
        return Model(), {k: learned[k] for k in ("centre", "known", "owner", "weights")}
    except (ImportError, OSError, ValueError) as e:
        logging.getLogger(__name__).warning("The helper is matching by words only: %s", e)
        return None


def ranked(question: str) -> list[tuple[float, str]]:
    """Every topic with its score, best first."""
    score, trained = by_words(question), mind()
    if trained:
        import numpy as np
        model, m = trained
        v = model.embed([clean(question)], m["centre"])[0]
        guess = np.exp(v @ m["weights"] - (v @ m["weights"]).max())
        guess, near = guess / guess.sum(), m["known"].astype("f4") @ v
        for i, t in enumerate(score):
            score[t] = 0.6 * score[t] + float(guess[i]) + float(np.sort(near[m["owner"] == i])[-3:].mean())
    return sorted(((s, t) for t, s in score.items()), reverse=True)


def bare(question: str) -> str:
    """A question without its punctuation and its "bro, please"."""
    row = re.findall(r"\w+", clean(question))
    return " ".join([w for w in row if w not in FILLER] or row)


@lru_cache(1)
def exact() -> dict[str, str]:
    return {bare(q): t for t, v in book()[0].items() for q in v["q"]}


def topic(question: str) -> tuple[str | None, list[str]]:
    """The topic to answer with, or None and the likeliest ones when it is not sure."""
    text = clean(question)
    if INSIDE.search(text) and not (FORGOT.search(text) and "password" in text and not re.search(r"\b(admin|manager|kartik|user|someone|instructions?|rules)\b", text)):
        return "secret", []
    same = exact().get(bare(question))
    if same:
        return same, []
    best = ranked(question)
    return (best[0][1] if best[0][0] - best[1][0] >= SURE else None), [t for _, t in best[:3]]


def language(question: str) -> str:
    if re.search("[\u0900-\u097f]", question):
        return "hi"
    return "hi" if HINDI & set(re.findall(r"[a-z]+", clean(question))) else "en"


def ask(question: str) -> dict:
    topics = book()[0]
    (name, near), lang = topic(question), language(question)
    if name and name != "off":
        return {"answer": topics[name][lang], "more": []}
    near = [] if name or near[0] == "off" else [t for t in near if t not in ("off", "secret")]
    offer = (near or FIRST)[:3]
    return {"answer": CHOICES[lang] if near else topics["off"][lang], "more": [topics[t]["q"][0].capitalize() + "?" for t in offer]}
