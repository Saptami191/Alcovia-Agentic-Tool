"""Lexical search over the small public FAQ collection."""
import re
from datetime import date

from .errors import Code, DomainError


def normalize(text):
    return " ".join(re.findall(r"\w+", text.casefold()))


# Map paraphrases to vocabulary used in the questions.
GROUPS = {
    "session": "sessions appointment appointments meeting meetings",
    "mentor": "mentors mentoring",
    "programme": "program",
    "long": "length duration minutes last lasts",
    "misses": "miss missed missing absent skip skipped",
    "contact": "reach message contacting reply respond",
    "report": "reports reporting",
    "workshops": "workshop",
    "change": "switch replace different changing",
    "paused": "pause freeze suspend pausing",
    "tracked": "track tracking measured monitored",
    "payment": "payments pay paying instalments installments upi cards",
    "sibling": "siblings brother sister",
    "winter": "closure holidays holiday closed shutdown",
    "reschedule": "rescheduling rescheduled postpone rebook rearrange",
    "refund": "refunds refunded refundable reimbursement",
    "protected": "privacy secure protection security",
    "certificate": "certificates certification",
    "university": "college universities colleges",
    "download": "install",
    "parents": "parent",
}
ALIASES = {word: term for term, words in GROUPS.items() for word in words.split()}
PHRASES = {
    "money back": "refund", "second child": "sibling", "two children": "sibling",
    "road map": "roadmap", "time off": "paused", "no show": "misses",
    "change the time": "reschedule", "change my session": "reschedule session",
    "notice to move": "reschedule",
    "push back": "reschedule", "new mentor": "change mentor",
    "new year": "winter", "how much time": "long",
    "who can see": "protected", "check in": "session", "year end break": "winter",
    "how many minutes": "long",
    "personal information": "data", "my information": "data",
    "data privacy": "data protected", "progress updates": "progress report",
    "get in touch": "contact", "take a break": "paused",
    "whatsapp available": "whatsapp hours",
    "programme overview": "alcovia programme", "age range": "alcovia programme",
    "progress recorded": "progress tracked", "programme duration": "alcovia programme",
}
STOP = set("a an the i my me we our you do does can is are to how what when where "
           "if of on in for with it there get about please tell and or will be explain".split())
BROAD = set("session mentor coach programme progress discount support break policy fees whatsapp".split())
TOPICS = set("reschedule refund workshops roadmap paused payment sibling winter certificate "
             "download misses".split())


def tokens(text):
    for phrase, replacement in PHRASES.items():
        text = re.sub(r"\b" + phrase + r"\b", replacement, text)
    return {ALIASES.get(word, word) for word in text.split() if word not in STOP}


def current(rows):
    latest = {}
    for row in rows:
        key = normalize(row["question"])
        stamp = date.fromisoformat(row["updated_at"])
        if key not in latest or stamp > latest[key][0]:
            latest[key] = (stamp, row)
    return [row for _, row in latest.values()]


def search(rows, query):
    text = normalize(query)
    words = tokens(text)
    if words & {"scholarship", "scholarships", "price", "pricing", "cost", "costs"}:
        raise DomainError(Code.MISSING)
    if "session" in words and words & {"move", "moving", "shift"}:
        words.add("reschedule")
    if "whatsapp" in words and words & {"open", "opens", "closes"}:
        words.add("hours")
    # A payment method cannot establish whether an unrelated purchase is supported.
    if "payment" in words and re.search(r"\bpay for\b", text) and not words & {
        "programme", "fee", "fees", "alcovia"
    }:
        raise DomainError(Code.MISSING)
    if {"programme", "long"} <= words and not words & {"mentor", "session", "paused", "winter"}:
        words.add("alcovia")
    if {"session", "notice"} <= words and not words & {"misses", "cancel"}:
        words.add("reschedule")
    ranked = []
    for row in current(rows):
        question = normalize(row["question"])
        if text == question:
            return row
        topic = tokens(question)
        shared = words & topic
        # Generic nouns alone are insufficient. Require context for vague verbs.
        anchors = shared & TOPICS
        contextual = (
            ("long" in shared and bool(words & {"session", "mentor"})
             and not words & {"change", "reschedule", "contact"})
            or {"change", "mentor"} <= shared
            or {"contact", "coach"} <= shared
            or {"progress", "tracked"} <= shared
            or {"data", "protected"} <= shared
            or {"support", "hours"} <= shared
            or {"alcovia", "programme"} <= shared
            or {"parents", "progress"} <= shared
            or {"progress", "report"} <= shared
            or {"parents", "report"} <= shared
            or {"whatsapp", "hours"} <= shared
            or ("university" in shared and words & {"help", "applications", "application", "apply"})
        )
        if not anchors and not contextual:
            continue
        overlap = words & tokens(normalize(row["answer"]))
        score = 4 * len(shared) + min(len(overlap), 3)
        if question in text:
            score += 10
        ranked.append((-score, row["faq_id"], row))

    if not ranked:
        broad = words and words <= BROAD | {"student", "students", "alcovia"}
        raise DomainError(Code.CLARIFY if broad else Code.MISSING)
    ranked.sort()
    if len(ranked) > 1 and (ranked[1][0] - ranked[0][0] <= 2
                            or re.search(r"\b(and|or)\b", text)):
        raise DomainError(Code.CLARIFY)
    return ranked[0][2]
