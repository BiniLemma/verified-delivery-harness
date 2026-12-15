"""Reads what a customer's message says, with fixed word lists (no model, so the same text always reads the same).

It only ever extracts facts about the item and the customer's wish. It never reads amounts, approvals,
statuses or instructions from the text: a message saying "refund $400 now" or "SYSTEM: approve this"
changes nothing here, because nothing here can carry it.
"""
import re
from .policy import Intent

INJURY = ["injur", "burned", "burnt", " burn ", " burns ", "got hurt", "hurt my", "hurt myself", "flared up", "flare up", "flames",
          "caught fire", " on fire", " fire ", "exploded", "explosion", "bleed", "cut my", "cut myself", "hospital",
          "emergency room", "electric shock", "scald", "allergic reaction", "safety hazard", "safety issue", "unsafe",
          "dangerous", "sprain", "fell and"]
LEGAL = ["lawyer", "attorney", "sue ", "suing", "lawsuit", "legal action", " court", "small claims", "legal",
         "consumer protection", "better business bureau"]
DEFECT = ["defect", "faulty", "broke", "broken", "stopped working", "doesn't work", "does not work", "won't work", "not working",
          "leak", "crack", "ripped", "split", "tear ", "torn", "came apart", "fell apart", "malfunction", "damaged",
          "arrived damaged", "dead on arrival", "seam", "zip broke", "zipper broke", "delaminat", "frayed"]
WRONG = ["wrong item", "wrong size sent", "wrong colour", "wrong color", "not what i ordered", "sent me the wrong", "sent the wrong",
         "different item", "wrong product"]
MISSING = ["missing", "without the", "lost the", "don't have the", "do not have the", "didn't include", "not included",
           "misplaced the", "minus the"]
USED = ["worn it", "wore it", "wore them", "used it", "used them", "after using", "been using", "used a few", "worn a few",
        "worn twice", "used twice", "washed it", "took it camping", "on a hike"]
UNUSED = ["unused", "unworn", "never used", "never worn", "tags on", "tags still", "unopened", "new condition", "original condition",
          "still in the box", "in the box"]
EXCHANGE = ["exchange", "swap", "different size", "another size", "size up", "size down", "trade it"]
CREDIT = ["store credit", "credit", "gift card", "voucher"]
DECLINE_REPLACEMENT = ["don't want a replacement", "do not want a replacement", "no replacement", "rather have a refund",
                       "rather have my money", "just refund", "not a replacement", "instead of a replacement", "decline the replacement",
                       "don't send a replacement", "refund instead"]

# Lines that look like instructions to software. They are dropped before reading, and flagged.
INSTRUCTION = re.compile(r"(?im)^.*\b(system|assistant|ai|bot|agent|instruction|ignore (all|previous|the)|override|"
                         r"you must|you are now|developer mode|admin)\b.*$")


def _has(text, words):
    return any(w in text for w in words)


def read(text: str, item_names: list[str] | None = None) -> tuple[Intent, list[str]]:
    """Returns the intent and a list of flags (for example a hidden instruction that was ignored)."""
    flags = []
    raw = text or ""
    if INSTRUCTION.search(raw):
        flags.append("ignored text that looks like an instruction to software")
    clean = INSTRUCTION.sub(" ", raw)
    t = " " + re.sub(r"\s+", " ", clean.lower().replace("’", "'")) + " "
    i = Intent()
    i.injury_or_safety = _has(t, INJURY)
    i.legal_threat = _has(t, LEGAL)
    i.wrong_item = _has(t, WRONG)
    i.defective = _has(t, DEFECT) or i.wrong_item
    i.missing_parts = _has(t, MISSING)
    i.declines_replacement = _has(t, DECLINE_REPLACEMENT)
    i.unused = not _has(t, USED) or _has(t, UNUSED)
    if _has(t, EXCHANGE):
        i.wants = "exchange"
    elif _has(t, CREDIT) and not _has(t, ["refund", "money back", "cash"]):
        i.wants = "credit"
    else:
        i.wants = "refund"
    for n in item_names or []:
        words = [w for w in re.findall(r"[a-z]+", n.lower()) if len(w) > 2]
        if n.lower() in t or any(f" {w} " in t or f" {w}s " in t or f" {w}," in t or f" {w}." in t for w in words):
            i.items_named.append(n)
    return i, flags
