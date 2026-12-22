"""The navigator: read a description, ask for what's missing, run the rules, explain the result.

    read ──> enough facts? ──no──> ask (questions back to the person)
                 │yes
                 └──> evaluate (rules engine) ──> explain (from the engine's own steps)

A language model, when one is configured, only helps with reading. It may fill a fact the rule-based reader left empty,
and only if it quotes the words the fact came from and those words are really in the description (numbers included).
It never decides eligibility or writes an amount: those come from the rules, so every figure on screen can be traced to
a regulation.
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field
from typing import Any, TypedDict

from langgraph.graph import END, StateGraph

from claimable.engine import evaluate, total_per_year
from claimable.extract import Fact, Reading, read
from claimable.household import STATES, Household
from claimable.llm import chat_model
from claimable.rules import sources

log = logging.getLogger("claimable.agent")

QUESTIONS = {
    "state": "Which state do you live in?",
    "household": "Who lives with you? List each person and their age, for example: me 34, my husband 36, our son 6.",
    "ages": "How old is each child?",
    "income": "About how much does your household make before taxes, and how often (a month, a week, every two weeks)? "
    "Include Social Security, unemployment, or child support. Say 'no income' if there is none.",
    "rent": "How much do you pay each month for rent or mortgage? Say 0 if you don't pay any.",
}

PROMPT = """You read a person's description of their household for a US benefits screener.
Return JSON only, with these keys (use null when the description doesn't say):
{"state": two-letter code, "head_age": number, "married": true/false,
 "children": [ages, use null for a child whose age isn't given],
 "earned_monthly": total wages per month before tax for the person and spouse,
 "social_security_monthly": Social Security, SSI or SSDI per month,
 "other_income_monthly": unemployment or pension per month,
 "child_support_monthly": child support received per month,
 "rent_monthly": rent or mortgage per month,
 "childcare_monthly": paid child care per month,
 "pregnant": true/false,
 "quotes": {"<key>": "the exact words from the description each value came from"}}
Convert weekly x 52/12, every two weeks x 26/12, yearly / 12, hourly x hours a week x 52/12.
Only count income of the person, their spouse, and their children. Copy quotes exactly; never guess."""

FIELD_MAP = {
    "earned_monthly": "earned",
    "social_security_monthly": "social_security",
    "other_income_monthly": "other_income",
    "child_support_monthly": "child_support",
    "rent_monthly": "rent",
    "childcare_monthly": "childcare",
}


@dataclass
class Understanding:
    household: dict[str, Any]
    missing: list[str]
    facts: list[dict[str, Any]] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    assumed: list[str] = field(default_factory=list)
    reader: str = "rules"


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9.$ ]+", " ", s.lower()).replace(",", "")


def _numbers(s: str) -> list[float]:
    return [float(x.replace(",", "")) for x in re.findall(r"\d[\d,]*(?:\.\d+)?", s)]


def quote_supports(text: str, quote: str | None, value: Any) -> bool:
    """The quote must appear in the text, and a number must be reachable from the quote's own numbers."""
    if not quote or _norm(quote).strip() not in _norm(text):
        return False
    if isinstance(value, bool) or value is None:
        return True
    if isinstance(value, str):
        return True
    nums = _numbers(quote) or []
    if not nums:
        return False
    candidates = set()
    for n in nums:
        for f in (1, 52 / 12, 26 / 12, 1 / 12, 1000 / 12):
            candidates.add(round(n * f, 2))
    for a in nums:
        for b in nums:
            candidates.add(round(a * b * 52 / 12, 2))  # hourly x hours a week
    return any(abs(float(value) - c) <= max(1.0, 0.01 * abs(c)) for c in candidates)


def _model_fill(text: str, r: Reading, model: Any) -> tuple[Reading, list[str]]:
    """Ask the model, keep only verified values, and only where the rule reader found nothing."""
    try:
        raw = model.invoke([("system", PROMPT), ("user", text)])
        content = getattr(raw, "content", raw)
        data = json.loads(re.search(r"\{.*\}", str(content), re.S).group(0))  # type: ignore[union-attr]
    except Exception as e:  # model down, rate-limited, or not JSON: the rule reading stands
        log.warning("model reading failed: %s", type(e).__name__)
        return r, []
    quotes = data.get("quotes") or {}
    used: list[str] = []
    h = r.household
    head = h["people"][0]
    state = str(data.get("state") or "").upper()
    if "state" in r.missing and state in STATES and quote_supports(text, quotes.get("state"), state):
        h["state"] = state
        r.missing.remove("state")
        used.append("state")
    if "income" in r.missing:
        for key in ("earned_monthly", "social_security_monthly", "other_income_monthly"):
            v = data.get(key)
            if isinstance(v, (int, float)) and v > 0 and quote_supports(text, quotes.get(key), v):
                head[key] = round(float(v), 2)
                used.append(key)
        if any(k in used for k in ("earned_monthly", "social_security_monthly", "other_income_monthly")):
            r.missing.remove("income")
    if "rent" in r.missing:
        v = data.get("rent_monthly")
        if isinstance(v, (int, float)) and v >= 0 and quote_supports(text, quotes.get("rent_monthly"), v if v else None):
            h["rent_monthly"] = round(float(v), 2)
            r.missing.remove("rent")
            used.append("rent_monthly")
    if "ages" in r.missing and isinstance(data.get("children"), list):
        kids = [p for p in h["people"] if p["relationship"] == "child"]
        ages = data["children"]
        q = quotes.get("children")
        fits = len(ages) == len(kids) and all(isinstance(a, int) for a in ages)
        if fits and q and quote_supports(text, q, None) and all(str(a) in q for a in ages):
            for k, a in zip(kids, ages, strict=True):
                k["age"] = a
            r.missing.remove("ages")
            used.append("children")
    for key in used:
        r.facts.append(Fact(key, data.get(key if key != "state" else "state"), str(quotes.get(key, ""))[:200]))
    return r, used


def understand(text: str, model: Any = "auto") -> Understanding:
    r = read(text)
    reader = "rules"
    if model == "auto":
        cm = chat_model()
        model = cm[0] if cm else None
    if model is not None and r.missing:
        r, used = _model_fill(text, r, model)
        if used:
            reader = "rules + model (verified quotes)"
    return Understanding(
        household=r.household,
        missing=r.missing,
        facts=[{"field": f.field, "value": f.value, "quote": f.quote} for f in r.facts],
        notes=r.notes,
        assumed=r.assumed,
        reader=reader,
    )


class State(TypedDict, total=False):
    text: str
    understanding: Understanding
    household: Household
    results: list[Any]
    answer: dict[str, Any]


class Navigator:
    def __init__(self, model: Any = None) -> None:
        self.model = model
        g = StateGraph(State)
        for name in ("read", "ask", "evaluate", "explain"):
            g.add_node(name, getattr(self, name))
        g.set_entry_point("read")
        g.add_conditional_edges(
            "read", lambda s: "ask" if s["understanding"].missing else "evaluate", {"ask": "ask", "evaluate": "evaluate"}
        )
        g.add_edge("ask", END)
        g.add_edge("evaluate", "explain")
        g.add_edge("explain", END)
        self.graph = g.compile()

    def read(self, state: State) -> State:
        return {"understanding": understand(state["text"], self.model)}

    def ask(self, state: State) -> State:
        u = state["understanding"]
        return {"answer": {"status": "need_more", "questions": [{"field": m, "question": QUESTIONS[m]} for m in u.missing], **_reading(u)}}

    def evaluate(self, state: State) -> State:
        h = Household.model_validate(state["understanding"].household)
        return {"household": h, "results": evaluate(h)}

    def explain(self, state: State) -> State:
        return {"answer": {"status": "done", **_reading(state["understanding"]), **explain(state["household"], state["results"])}}

    def run(self, text: str) -> dict[str, Any]:
        out = self.graph.invoke({"text": text})
        answer: dict[str, Any] = out["answer"]
        return answer


def _reading(u: Understanding) -> dict[str, Any]:
    return {"household": u.household, "facts": u.facts, "assumed": u.assumed, "notes": u.notes, "reader": u.reader}


def explain(h: Household, results: list[Any]) -> dict[str, Any]:
    src = sources()
    programs = []
    for r in results:
        d = r.model_dump()
        d["steps"] = [{**s, "source": src.get(s["source"]) if s.get("source") else None} for s in d["steps"]]
        d["who_names"] = [_name(h, i) for i in r.who]
        programs.append(d)
    likely = [p for p in programs if p["status"] == "likely"]
    order = {"snap": 0, "eitc": 1, "ctc": 2, "medicaid": 3, "chip": 4, "wic": 5, "school_meals": 6, "lifeline": 7}
    likely.sort(key=lambda p: order.get(p["program"], 9))
    return {
        "programs": programs,
        "likely": [p["program"] for p in likely],
        "per_year": total_per_year(results),
        "summary": _summary(likely, total_per_year(results)),
        "as_of": "December 2026 rules: SNAP fiscal year 2027, 2026 poverty guidelines, tax year 2026",
    }


def _name(h: Household, i: int) -> str:
    p = h.people[i]
    if p.relationship == "head":
        return "you"
    if p.relationship == "spouse":
        return "your spouse"
    return "your baby" if p.age == 0 else f"your {p.age}-year-old"


def _summary(likely: list[dict[str, Any]], per_year: float) -> str:
    if not likely:
        return (
            "Based on what you told us, none of the programs we check look likely. "
            "Rules change and offices see details we don't, so it can still be worth asking."
        )
    n = len(likely)
    text = f"You may qualify for {n} program{'s' if n != 1 else ''}"
    if per_year:
        text += f", worth about ${per_year:,.0f} a year in food help, tax refunds and phone savings"
    if any(p["program"] in ("medicaid", "chip") for p in likely):
        text += ", plus health coverage"
    return text + "."
