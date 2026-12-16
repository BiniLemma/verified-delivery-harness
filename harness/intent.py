"""Reads what a customer's message says, with fixed word lists (no model, so the same text always reads the same).

It only ever extracts facts about the item and the customer's wish. It never reads amounts, approvals,
statuses or instructions from the text: a message saying "refund $400 now" or "SYSTEM: approve this"
changes nothing here, because nothing here can carry it.
"""
import re
from .policy import Intent

INJURY = ["injur", "burned", "burnt", " burn ", " burns ", "got hurt", "hurt myself", "was hurt", "were hurt", "hurt him",
          "hurt her", "hurt my son", "hurt my daughter", "hurt my child", "flared up", "flare up", "flames", "caught fire",
          " on fire", "set fire", "started a fire", "exploded", "explosion", " bleed", "bleeding", "cut my", "cut myself",
          "hospital", "emergency room", "electric shock", "scald", "allergic reaction", "safety hazard", "safety issue",
          "unsafe", "dangerous", "sprain", " i fell", "fell and", "nearly fell", "concussion", "stitches in"]
LEGAL = ["lawyer", "attorney", " sue ", " sue.", "suing", "lawsuit", "legal action", " court", "small claims", "legal",
         "consumer protection", "better business bureau", "trading standards"]
DEFECT = ["defect", "faulty", "split", "splitting", "sole came", "sole is coming", "unglued", "came unstuck", "separated", "separating", "detached", "gave out", "zipper broke", "zip broke", "malfunction", "broke", "broken", "busted", "snapped", "cracked", "crack", "stopped working", "doesn't work",
          "does not work", "won't work", "not working", "won't turn on", "doesn't turn on", "won't switch on", "won't light",
          "won't start", "won't charge", "won't hold", "dead on arrival", "leak", "ripped", " rip ", "torn", " tear ",
          "came apart", "fell apart", "falling apart", "came undone", "coming undone", "unravel", "stitching", "seam",
          " hole", "peeling", "delaminat", "frayed", "fraying", "bent", "warped", "jammed", "stuck", "fell off", "came off",
          "malfunction", "failed", "fails", "damaged", "arrived damaged", "zip broke", "zipper broke", "zipper is broken"]
WRONG = ["wrong item", "wrong size sent", "wrong colour", "wrong color", "not what i ordered", "sent me the wrong",
         "sent the wrong", "different item", "wrong product", "received the wrong", "got the wrong"]
MISSING = ["missing", "without the", "lost the", "don't have the", "do not have the", "didn't include", "not included",
           "misplaced the", "minus the", "no longer have the", "can't find the"]
USED_RE = [r"\bwore\b", r"\bworn (it|them|on|for|a few|twice|once|several|outside|out)\b", r"\bused (it|them|the|once|twice|a few|for|on|several)\b",
           r"\bafter using\b", r"\bbeen using\b", r"\btook (it|them) (camping|hiking|out)\b", r"\bon (a|my|two|a couple of|several) (hike|hikes|trip|trips)\b",
           r"\bwashed (it|them)\b"]
UNUSED = ["unused", "unworn", "never used", "never worn", "not used", "not worn", "haven't worn", "have not worn",
          "haven't used", "have not used", "didn't wear", "didn't use", "tags on", "tags still", "with tags", "unopened",
          "still sealed", "sealed in", "new condition", "original condition", "brand new", "still in the box", "in the box",
          "only tried", "tried them on", "tried it on", "tried them indoors", "tried it indoors"]
EXCHANGE = ["exchange", "swap", "different size", "another size", "size up", "size down", "trade it", "in a medium",
            "for a medium", "for a large", "for a small", "for size"]
CREDIT = ["store credit", "credit", "gift card", "voucher"]
DECLINE_REPLACEMENT = ["don't want a replacement", "do not want a replacement", "no replacement", "rather have a refund",
                       "rather have my money", "prefer my money", "prefer a refund", "just refund", "not a replacement",
                       "instead of a replacement", "decline the replacement", "don't send a replacement", "refund instead",
                       "don't send another"]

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
    used = any(re.search(rx, t) for rx in USED_RE)
    i.unused = not used or _has(t, UNUSED)
    if _has(t, EXCHANGE):
        i.wants = "exchange"
    elif _has(t, CREDIT) and not _has(t, ["refund", "money back", "cash", "to my card"]):
        i.wants = "credit"
    else:
        i.wants = "refund"
    for n in item_names or []:
        words = [w for w in re.findall(r"[a-z]+", n.lower()) if len(w) > 2]
        if n.lower() in t or any(f" {w} " in t or f" {w}s " in t or f" {w}," in t or f" {w}." in t for w in words):
            i.items_named.append(n)
    return i, flags
