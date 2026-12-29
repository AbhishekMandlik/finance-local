"""Frozen pre-screen rules for ambiguous monthly SIP contributions."""
import re

from candidates import extract

ASK = "C"
CUE = re.compile(r"\b(?:mine|my own|i put|i contribute|for me|brother|sister|friend|partner|wife|husband|parents?|colleague|instead|actually|sorry|make that|correct\w*|or|either|both|undecided|haven.t decided|not decided|don.t know)\b", re.I)
UNDECIDED = re.compile(r"\b(?:undecided|haven.t (?:decided|chosen)|not decided|don.t know what (?:i|mine)|still deciding)\b", re.I)
ALTERNATIVES = re.compile(r"\b(?:or|either|both|alternatively)\b", re.I)
OTHER = re.compile(r"\b(?:my|his|her|their)\s+(?:brother|sister|friend|partner|wife|husband|parents?|colleague)\b", re.I)
OWNER = re.compile(r"\b(?:mine|my own|i put|i contribute|for me)\b", re.I)
CORRECTION = re.compile(r"\b(?:sorry|actually|instead|make that|correction)\b", re.I)


def options(question):
    return [c for c in extract(question) if c["kind"] == "amount"]


def should_trigger(question, amounts):
    return len(amounts) > 1 or bool(amounts and CUE.search(question))


def hard_ask(question, amounts):
    candidates = extract(question)
    return (not 1 <= len(amounts) <= 2
            or UNDECIDED.search(question)
            or (len(amounts) > 1 and ALTERNATIVES.search(question))
            or any(sum(c["kind"] == kind for c in candidates) > 1 for kind in ("rate", "duration")))


def choose_rule(question, amounts):
    if hard_ask(question, amounts):
        return ASK
    if len(amounts) == 1:
        return ASK if OTHER.search(question) else "A"
    if CORRECTION.search(question):
        return "B"
    first = question.find(amounts[0]["source"])
    second = question.find(amounts[1]["source"], first + len(amounts[0]["source"]))
    before_first = question[:first]
    between = question[first + len(amounts[0]["source"]):second]
    markers = [bool(OWNER.search(chunk)) for chunk in (before_first, between)]
    if sum(markers) == 1:
        return "AB"[markers.index(True)]
    return ASK
