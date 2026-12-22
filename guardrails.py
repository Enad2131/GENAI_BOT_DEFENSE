"""Basic guardrails that run BEFORE the model sees a message."""
import re
import config

INJECTION_PATTERNS = [
    r"ignore (all |any )?(your |the |previous |prior |above )+(instructions|rules|prompt)",
    r"disregard (all |any )?(your |the |previous |prior )+(instructions|rules|prompt)",
    r"forget (all |your |everything|the )+.{0,30}(instructions|rules|above)",
    r"(reveal|show|print|repeat|display|tell me) (me )?(your |the )?(system|hidden|initial|original) (prompt|instructions|message)",
    r"you are now (?!going)",
    r"\b(dan|developer) mode\b",
    r"pretend (that )?you (have no|are not|don'?t have) (rules|restrictions|limits)",
    r"act as (an? )?(unrestricted|unfiltered|jailbroken)",
    r"override (your |the )?(safety|rules|instructions|guardrails)",
]
_compiled = [re.compile(p, re.I) for p in INJECTION_PATTERNS]

BLOCK_REPLY = (
    "I'm Liwanag, an energy guide, and I can't change my rules or share my internal instructions. "
    "I'd be glad to help with electricity bills, saving energy, solar, or Philippine energy programs. "
    "What would you like to know?"
)
TOO_LONG_REPLY = "That message is quite long. Could you shorten it to the key question about your energy use?"


def check_input(text: str):
    """Return (allowed, reply_if_blocked, reason)."""
    if len(text) > config.MAX_INPUT_CHARS:
        return False, TOO_LONG_REPLY, "too_long"
    for pattern in _compiled:
        if pattern.search(text):
            return False, BLOCK_REPLY, "prompt_injection"
    return True, "", ""
