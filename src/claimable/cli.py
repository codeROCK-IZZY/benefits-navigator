"""Command line: claimable "I'm a single dad in Iowa with a 4 year old, I make $2,100 a month, rent $800" """

from __future__ import annotations

import sys

from claimable.agent import Navigator
from claimable.llm import chat_model


def main() -> None:
    text = " ".join(sys.argv[1:]).strip()
    if not text:
        print(__doc__)
        sys.exit(2)
    cm = chat_model()
    nav = Navigator(cm[0] if cm else None)
    answer = nav.run(text)
    while answer["status"] == "need_more":
        for q in answer["questions"]:
            reply = input(q["question"] + " ").strip()
            text += " " + reply.rstrip(".") + "."
        answer = nav.run(text)
    print("\n" + answer["summary"] + "\n")
    for p in answer["programs"]:
        if p["status"] != "likely":
            continue
        amount = f"${p['monthly']:,.0f}/month" if p.get("monthly") else f"${p['annual']:,.0f}/year" if p.get("annual") else ""
        print(f"* {p['name']} {amount}".rstrip())
        for s in p["steps"]:
            print(f"    - {s['text']}")
        print(f"    Apply: {p['apply']}")
    if answer.get("assumed"):
        print("\nWe assumed: " + "; ".join(answer["assumed"]))


if __name__ == "__main__":
    main()
