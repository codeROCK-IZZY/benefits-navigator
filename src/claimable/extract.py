"""Reads a plain-language description of a household into the structured form the rules need, without a model.

It is deliberately conservative: every value it fills in comes with the words it was read from, and when a fact the rules
depend on is missing (state, who lives there, children's ages, income, housing cost) it asks instead of guessing.
Adults whose age isn't given are taken as 35; that only matters for rules with age limits, and the answer says so.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

STATE_NAMES = {
    "alabama": "AL",
    "alaska": "AK",
    "arizona": "AZ",
    "arkansas": "AR",
    "california": "CA",
    "colorado": "CO",
    "connecticut": "CT",
    "delaware": "DE",
    "district of columbia": "DC",
    "washington dc": "DC",
    "washington d.c.": "DC",
    "florida": "FL",
    "georgia": "GA",
    "hawaii": "HI",
    "idaho": "ID",
    "illinois": "IL",
    "indiana": "IN",
    "iowa": "IA",
    "kansas": "KS",
    "kentucky": "KY",
    "louisiana": "LA",
    "maine": "ME",
    "maryland": "MD",
    "massachusetts": "MA",
    "michigan": "MI",
    "minnesota": "MN",
    "mississippi": "MS",
    "missouri": "MO",
    "montana": "MT",
    "nebraska": "NE",
    "nevada": "NV",
    "new hampshire": "NH",
    "new jersey": "NJ",
    "new mexico": "NM",
    "new york": "NY",
    "north carolina": "NC",
    "north dakota": "ND",
    "ohio": "OH",
    "oklahoma": "OK",
    "oregon": "OR",
    "pennsylvania": "PA",
    "rhode island": "RI",
    "south carolina": "SC",
    "south dakota": "SD",
    "tennessee": "TN",
    "texas": "TX",
    "utah": "UT",
    "vermont": "VT",
    "virginia": "VA",
    "washington state": "WA",
    "washington": "WA",
    "west virginia": "WV",
    "wisconsin": "WI",
    "wyoming": "WY",
}
# Two-letter codes are only trusted in capitals ("in TX"), since "in", "or", "me", "ok" are ordinary words.
CODES = set(STATE_NAMES.values())

WORDS = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "twins": 2}
NUM = r"(?:\d+|a|an|one|two|three|four|five|six|seven|eight)"
KID_PLURAL = r"(?:kids|children|boys|girls|daughters|sons|grandkids|grandchildren|grandsons|granddaughters|babies)"
KID_SINGULAR = r"(?:kid|child|son|daughter|boy|girl|grandson|granddaughter|grandkid|grandchild|baby|toddler)"
KID_ANY = re.compile(rf"\b(?:{KID_PLURAL}|{KID_SINGULAR}|twins|newborn)\b", re.I)

SPOUSE = re.compile(r"\b(husband|wife|spouse|married)\b", re.I)
NOT_MARRIED = re.compile(r"\b(not married|unmarried|widow(ed|er)?|divorced|separated|my ex)\b", re.I)
PARTNER = re.compile(r"\b(boyfriend|girlfriend|partner|fianc[eé]e?)\b", re.I)
OTHER_SUBJECT = re.compile(r"\b(he|she|his|her|husband|wife|spouse|boyfriend|girlfriend)\b", re.I)
SELF_SUBJECT = re.compile(r"\b(i|i'm|im|me|my|we|we're|our|us|combined|between us)\b", re.I)

FREQ = [
    (re.compile(r"every (?:two|2) weeks|bi-?weekly|every other week", re.I), 26 / 12, "every two weeks"),
    (re.compile(r"(?:a|per|/|each) ?(?:week|wk)\b|weekly", re.I), 52 / 12, "a week"),
    (re.compile(r"(?:a|per|/|each) ?(?:month|mo)\b|monthly|a month", re.I), 1.0, "a month"),
    (re.compile(r"(?:a|per|/|each) ?(?:year|yr)\b|annual(?:ly)?|yearly|last year|this year", re.I), 1 / 12, "a year"),
    (re.compile(r"(?:an|per|/|each|a) ?(?:hour|hr)\b|hourly", re.I), None, "an hour"),
]
MONEY = re.compile(r"(\$\s?)?(\d{1,3}(?:,\d{3})+|\d+)(\.\d{1,2})?\s?(k\b)?", re.I)
HOURS = re.compile(r"(\d{1,2})\s*(?:hours|hrs|hr)\b(?:\s*(?:a|per|each|/)\s*week)?", re.I)

CATEGORY = [
    ("rent", re.compile(r"\b(rent|mortgage|property tax|insurance|room for|for a room|lot rent|my share)\b", re.I)),
    ("childcare", re.compile(r"\b(day ?care|child ?care|after ?school|babysit\w*|nanny|preschool)\b", re.I)),
    ("medical", re.compile(r"\b(medical|prescriptions?|medications?|doctor|copays?|dental)\b", re.I)),
    ("child_support", re.compile(r"\bchild support\b", re.I)),
    ("assets", re.compile(r"\b(savings?|in the bank|bank account|saved)\b", re.I)),
    ("social_security", re.compile(r"\b(social security|ssi|ssdi|disability)\b", re.I)),
    ("other_income", re.compile(r"\b(pension|unemployment|retirement|va benefits?|annuity)\b", re.I)),
    (
        "earned",
        re.compile(
            r"\b(make|makes|making|made|earn|earns|earning|bring home|brings home|clear|paid|salary|wages?|"
            r"work|works|working|job|tips|income|pays? me|gross)\b",
            re.I,
        ),
    ),
]


@dataclass
class Fact:
    field: str
    value: Any
    quote: str


@dataclass
class Reading:
    household: dict[str, Any]
    facts: list[Fact] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)  # state, household, ages, income, rent
    notes: list[str] = field(default_factory=list)
    assumed: list[str] = field(default_factory=list)


def _sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", text) if s.strip()]


def _num(word: str) -> int:
    return WORDS[word.lower()] if word.lower() in WORDS else int(word)


def find_state(text: str) -> tuple[str | None, str]:
    low = text.lower()
    if re.search(r"\b(?:d\.c\.|dc)\b", low):
        return "DC", "DC"
    for name in sorted(STATE_NAMES, key=len, reverse=True):
        m = re.search(rf"\b{re.escape(name)}\b", low)
        if m:
            if name == "virginia" and re.search(r"\bwest virginia\b", low):
                continue
            if name == "kansas" and re.search(r"\barkansas\b", low) and not re.search(r"(?<!ar)kansas", low):
                continue
            return STATE_NAMES[name], text[m.start() : m.end()]
    m = re.search(r"(?:\bin |, )([A-Z]{2})\b", text)
    if m and m.group(1) in CODES:
        return m.group(1), m.group(0).strip(", ")
    return None, ""


def _adult_ages(text: str) -> tuple[int | None, int | None, list[str]]:
    head = spouse = None
    quotes: list[str] = []
    m = re.search(r"\b(?:i'?m|i am|im)\s+(?:a\s+|only\s+|now\s+)?(\d{2})\b(?!\s*(?:months?|weeks?|%|hours?|hrs?))", text, re.I)
    if m:
        head = int(m.group(1))
        quotes.append(m.group(0))
    m = re.search(r"\b(?:me|i)\s*\((\d{2})\)", text, re.I)
    if m and head is None:
        head = int(m.group(1))
        quotes.append(m.group(0))
    m = re.search(r"\b(?:husband|wife|spouse)\s*(?:\((\d{2})\)|is (\d{2})\b)", text, re.I) or re.search(
        r"\b(?:he's|she's|he is|she is)\s+(\d{2})\b(?!\s*(?:months?|weeks?))", text, re.I
    )
    if m:
        spouse = int(next(g for g in m.groups() if g))
        quotes.append(m.group(0))
    m = re.search(r"\bboth\s+(\d{2})\b", text, re.I)
    if m:
        head = head or int(m.group(1))
        spouse = spouse or int(m.group(1))
        quotes.append(m.group(0))
    m = re.search(r"\b(?:couple|and i are|we are|we're)\b[^.]*?\b(\d{2}) and (\d{2})\b", text, re.I)
    if m and head is None and spouse is None:
        head, spouse = int(m.group(1)), int(m.group(2))
        quotes.append(m.group(0))
    m = re.search(
        r"(?<!\bmy )(?<!\bour )(?<!\ba )\b(\d{2})\s*(?:years?|yrs?)[- ]old\b(?!\s*(?:" + KID_SINGULAR + "|" + KID_PLURAL + r"))", text, re.I
    )
    if m and head is None:
        head = int(m.group(1))
        quotes.append(m.group(0))
    if head is None:
        for m in re.finditer(r",\s*(\d{2})\s*[,.]", text):
            if 19 <= int(m.group(1)) <= 99:
                head = int(m.group(1))
                quotes.append(m.group(0).strip(" ,."))
                break
    return head, spouse, quotes


def _children(sentences: list[str], adult_quotes: list[str]) -> tuple[list[int | None], list[str]]:
    """Ages of the children; None where a child is mentioned but no age is given."""
    kids: list[int | None] = []
    quotes: list[str] = []
    for s in sentences:
        s = re.sub(rf"\b(?:no|without|don't have any|dont have any|zero)\s+(?:{KID_PLURAL}|kid|child)\b", " ", s, flags=re.I)
        if not KID_ANY.search(s) and not re.search(r"\ba\s+\d{1,2}[- ]year[- ]old\b(?!\s+(?:woman|man|guy|dad|mom))", s, re.I):
            continue
        work = s
        for q in adult_quotes:
            work = work.replace(q, " ")
        work = re.sub(r"\$\s?[\d,]+(?:\.\d+)?", " ", work)  # money
        work = re.sub(
            r"\b[\d,]+(?:\.\d+)?\s*(?:a|an|per|every|each|/)\s*(?:month|mo|week|wk|year|yr|hour|hr|two weeks|2 weeks)\b",
            " ",
            work,
            flags=re.I,
        )
        work = re.sub(r"\b\d+\s*(?:hours|hrs|hr|%|k)\b", " ", work, flags=re.I)
        work = re.sub(r"\bfamily of \w+", " ", work, flags=re.I)
        work = re.sub(r"\bevery (?:two|2) weeks\b", " ", work, flags=re.I)
        ages: list[int] = []
        # Babies given in months ("8 months", "5 month old baby", "a baby 2 months ago") are age 0.
        infant_spans = list(re.finditer(r"\b(\d{1,2})[- ]months?(?:[- ]old| ago)?\b", work, re.I))
        for m in infant_spans:
            ages.append(0)
            quotes.append(m.group(0))
        work = re.sub(r"\b\d{1,2}[- ]months?(?:[- ]old| ago)?\b", " ", work, flags=re.I)
        newborn = len(re.findall(r"\bnewborn\b", work, re.I))
        ages += [0] * newborn
        count = None
        cm = re.search(rf"\b({NUM})\s+(?:\w+\s+)?{KID_PLURAL}\b", work, re.I) or re.search(r"\b(twins)\b", work, re.I)
        if cm:
            count = _num(cm.group(1))
            quotes.append(cm.group(0))
            work = work.replace(cm.group(0), " " * len(cm.group(0)), 1)
        else:
            pm = re.search(r"\b(?:mother|mom|father|dad|parent)\s+of\s+(\w+)\b", work, re.I)
            if pm and (pm.group(1).lower() in WORDS or pm.group(1).isdigit()):
                count = _num(pm.group(1))
                quotes.append(pm.group(0))
                work = work.replace(pm.group(0), " ", 1)
        for m in re.finditer(r"\b(\d{1,2})\b", work):
            a = int(m.group(1))
            if a <= 21:
                ages.append(a)
        if ages:
            quotes.append(s)
        singular = len(re.findall(rf"\b(?:a|an|one|my|our)\s+(?:\w+\s+)?{KID_SINGULAR}\b", work, re.I))
        if count is None:
            count = max(len(ages), singular if not kids else 0, 1 if KID_ANY.search(work) and not kids and not ages else 0)
        if len(ages) >= count:
            kids += ages[: max(count, len(ages))]
        else:
            kids += ages + [None] * (count - len(ages))
    return kids, quotes


def _amounts(sentence: str) -> list[tuple[float, float | None, str, int, int]]:
    """(amount, monthly factor or None for hourly, quote, start, end) for each money figure in the sentence."""
    out = []
    for m in MONEY.finditer(sentence):
        raw, has_dollar = m.group(0), bool(m.group(1))
        value = float(m.group(2).replace(",", "") + (m.group(3) or ""))
        if m.group(4):
            value *= 1000
        after = sentence[m.end() : m.end() + 28]
        before = sentence[max(0, m.start() - 30) : m.start()].lower()
        factor: float | None = 0.0
        label = ""
        for rx, f, lab in FREQ:
            hit = rx.match(after.strip()) or (rx.search(after[:22]) and not MONEY.search(after[:22].split(" a ")[0][1:]))
            if hit:
                factor, label = f, lab
                break
        if re.match(r"\s*(?:hours|hrs|hr|years?|yrs?|months?|weeks?|kids|children|%)\b", after, re.I) and not has_dollar:
            continue
        if not has_dollar and label == "":
            # A bare number only counts as money right after a money word: "rent is 650", "make 3400".
            if not re.search(
                r"(rent|mortgage|make|makes|made|earn|earns|pay|pays|paid|get|gets|is|costs?|share)\s*(?:is|of|about|around|~)?\s*$", before
            ):
                continue
            if value < 50:
                continue
        if value < 1:
            continue
        out.append((value, factor if label else 0.0, raw.strip() + ("" if not label else " " + label), m.start(), m.end()))
    return out


def read(text: str) -> Reading:
    sentences = _sentences(text)
    low = text.lower()
    state, sq = find_state(text)
    r = Reading(household={"state": state, "people": []})
    if state:
        r.facts.append(Fact("state", state, sq))
    else:
        r.missing.append("state")

    head_age, spouse_age, adult_quotes = _adult_ages(text)
    married = bool(SPOUSE.search(text)) and not re.search(r"\bnot married\b", low)
    partner_only = bool(PARTNER.search(text)) and not married
    if re.search(r"\bmy partner and i are married\b|\bmarried\b", low) and not re.search(r"\bnot married\b", low):
        married = True
        partner_only = False
    if NOT_MARRIED.search(text) and not re.search(r"\b(husband|wife)\b", low):
        married = False
    if spouse_age is not None and not married:
        married = True
    head: dict[str, Any] = {
        "age": head_age or 35,
        "relationship": "head",
        "earned_monthly": 0.0,
        "social_security_monthly": 0.0,
        "other_income_monthly": 0.0,
        "pregnant": False,
        "disabled": False,
    }
    if head_age is None:
        r.assumed.append("your age (we used 35)")
    else:
        r.facts.append(Fact("age", head_age, adult_quotes[0] if adult_quotes else str(head_age)))
    people = [head]
    spouse: dict[str, Any] | None = None
    if married:
        spouse = {
            "age": spouse_age or 35,
            "relationship": "spouse",
            "earned_monthly": 0.0,
            "social_security_monthly": 0.0,
            "other_income_monthly": 0.0,
            "pregnant": False,
            "disabled": False,
        }
        people.append(spouse)
        # The spouse may be known only from a second adult age ("me 34, him 36"), so fall back to that quote.
        said = SPOUSE.search(text)
        r.facts.append(Fact("spouse", True, said.group(0) if said else (adult_quotes[-1] if adult_quotes else "")))
        if spouse_age is None:
            r.assumed.append("your spouse's age (we used 35)")
    if partner_only:
        r.notes.append(
            "An unmarried partner's income isn't counted here. If you buy and cook food together, SNAP counts "
            "them, so tell the SNAP office about them."
        )

    kids, kid_quotes = _children(sentences, adult_quotes)
    fam = re.search(r"\bfamily of (\w+)\b", low)
    if fam and (fam.group(1) in WORDS or fam.group(1).isdigit()):
        extra = _num(fam.group(1)) - len(people) - len(kids)
        if extra > 0:
            kids += [None] * extra
    for a in kids:
        people.append(
            {
                "age": a,
                "relationship": "child",
                "earned_monthly": 0.0,
                "social_security_monthly": 0.0,
                "other_income_monthly": 0.0,
                "pregnant": False,
                "disabled": False,
            }
        )
    if kids:
        r.facts.append(Fact("children", [a for a in kids], "; ".join(dict.fromkeys(kid_quotes))[:200]))
    if any(a is None for a in kids):
        r.missing.append("ages")

    known_household = bool(
        married
        or kids
        or partner_only
        or fam
        or re.search(
            r"\b(single|alone|by myself|on my own|no kids|no children|widow\w*|just me|myself|live with my|"
            r"grandma|grandpa|dorm|roommates?)\b",
            low,
        )
    )
    if not known_household:
        r.missing.append("household")

    if re.search(r"\b(?:i'?m|i am|im)\s+(?:\w+\s+){0,3}pregnant\b|\bpregnant\b", low) and not re.search(r"\bnot pregnant\b", low):
        target = spouse if spouse and re.search(r"\b(wife|she)\s+(?:is|'s)\s+(?:\w+\s+){0,2}pregnant\b", low) else head
        target["pregnant"] = True
        r.facts.append(Fact("pregnant", True, "pregnant"))

    for s in sentences:
        if re.search(r"\b(disabled|disability|ssdi|ssi|can't work because)\b", s, re.I):
            target = spouse if spouse and OTHER_SUBJECT.search(s) and not re.search(r"\b(i'm|i am|im)\b", s, re.I) else head
            if not re.search(r"\bnot disabled\b", s, re.I):
                target["disabled"] = True
                r.facts.append(Fact("disabled", True, s[:120]))

    income_known = bool(
        re.search(
            r"\b(no income|not working|don't work|do not work|dont work|no pay|can't work|cannot work|unemployed and|"
            r"nothing else|stay home|stay at home|home with the kids|no job|not employed)\b",
            low,
        )
    )
    rent_known = bool(
        re.search(
            r"\b(no rent|don't pay rent|dont pay rent|not paying rent|for free|rent free|rent-free|own (?:my|our) "
            r"(?:house|home) outright|paid off|dorm)\b",
            low,
        )
    )
    rent = childcare = medical = support = assets = 0.0
    for s in sentences:
        hours_m = HOURS.search(s)
        hours = float(hours_m.group(1)) if hours_m else (40.0 if re.search(r"full[- ]time", s, re.I) else None)
        for value, factor, quote, start, end in _amounts(s):
            clause_start = max(s.rfind(",", 0, start), s.rfind(" and ", 0, start), s.rfind(";", 0, start), s.rfind(" but ", 0, start))
            before = s[clause_start + 1 : start] if clause_start >= 0 else s[:start]
            around = s[max(0, start - 60) : min(len(s), end + 40)]
            # The words before a figure decide what it is ("I make $1,500"); only if they say nothing, the words right
            # after it, up to the next clause ("$400 a month for daycare"), then anything nearby.
            after = re.split(r",| and | but |;", s[end : end + 40])[0]
            cat = next((name for name, rx in CATEGORY if rx.search(before)), None)
            if cat in (None, "earned"):  # "income" is generic: "no income except $400 a month child support"
                cat = next((name for name, rx in CATEGORY if name != "earned" and rx.search(after)), cat)
            if cat is None:
                for name, rx in CATEGORY:
                    if rx.search(around):
                        cat = name
                        break
            if cat is None:
                continue
            if factor is None:  # hourly
                if hours is None:
                    hours = 40.0
                    r.assumed.append("40 hours a week")
                monthly = value * hours * 52 / 12
            elif factor == 0.0:  # no period given
                monthly = value / 12 if value >= 10000 and cat in ("earned", "social_security", "other_income") else value
            else:
                monthly = value * factor
            monthly = round(monthly, 2)
            if cat == "rent":
                if re.search(r"\bmy share\b", s, re.I) and not re.search(r"\bmy share\b", s[:end], re.I):
                    continue  # "Rent is $600 split, my share is $300": the share is what this household pays
                rent += monthly
                rent_known = True
            elif cat == "childcare":
                childcare += monthly
            elif cat == "medical":
                medical += monthly
            elif cat == "child_support":
                support += monthly
            elif cat == "assets":
                assets += value
            else:
                speaker = re.sub(r"\b(?:my|our)\s+(?:husband|wife|spouse|partner|boyfriend|girlfriend)\b", "", before, flags=re.I)
                someone_else = OTHER_SUBJECT.search(before) and not SELF_SUBJECT.search(speaker)
                if someone_else and spouse is None:
                    if partner_only:
                        r.facts.append(Fact("not counted", monthly, quote))
                    continue  # someone outside the tax family (a partner or relative)
                target = spouse if someone_else and spouse is not None else head
                key = {"social_security": "social_security_monthly", "other_income": "other_income_monthly"}.get(cat, "earned_monthly")
                target[key] = round(target[key] + monthly, 2)
                income_known = True
            r.facts.append(Fact(cat, monthly if cat != "assets" else value, quote))
    if re.search(r"\bchild support\b", low):
        income_known = income_known or support > 0
    if not income_known and support == 0:
        r.missing.append("income")
    if not rent_known:
        r.missing.append("rent")

    if re.search(
        r"\b(utilities included|electric included|everything included|all bills included|dorm|for free|rent free|"
        r"not paying rent|don't pay rent|dont pay rent|staying with)\b",
        low,
    ):
        utilities = "none"
        if re.search(r"\bheat (?:is )?included\b", low) and re.search(r"\b(electric|water|phone)\b", low):
            utilities = "other_utilities"
    elif re.search(r"\bheat (?:is )?included\b", low):
        utilities = "other_utilities" if re.search(r"\b(electric|water|light)\b", low) else "none"
    else:
        utilities = "heating_cooling"
    if re.search(r"utilities", low) or re.search(r"\b(heat|heating|gas|electric|propane|oil|light bill)\b", low):
        r.facts.append(
            Fact(
                "utilities",
                utilities,
                next(m.group(0) for m in [re.search(r"[^.]*(utilit|heat|gas|electric|propane|oil|light)[^.]*", text, re.I)] if m),
            )
        )
    r.household.update(
        people=people,
        rent_monthly=round(rent, 2),
        utilities=utilities,
        childcare_monthly=round(childcare, 2),
        medical_monthly=round(medical, 2),
        child_support_received_monthly=round(support, 2),
        assets=round(assets, 2),
    )
    return r
