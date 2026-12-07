"""Small helpers shared by the open-access connectors."""
from __future__ import annotations

import re
from difflib import SequenceMatcher

from ..base import name_to_canon


def fold(t: str | None) -> str:
    """Lowercase alphanumerics only, for comparing titles."""
    return re.sub(r"[^a-z0-9]+", " ", (t or "").lower()).strip()


def close_title(a: str | None, b: str | None, threshold: float = 0.9) -> bool:
    """True when two titles are the same work, allowing for subtitles and punctuation."""
    fa, fb = fold(a), fold(b)
    if not fa or not fb:
        return False
    if fa == fb:
        return True
    short, long_ = sorted((fa, fb), key=len)
    if len(short) >= 12 and long_.startswith(short):  # "Title" vs "Title a subtitle"
        return True
    return SequenceMatcher(None, fa, fb).ratio() >= threshold


def quote_phrase(t: str) -> str:
    """Make a title safe inside a double-quoted search phrase."""
    return re.sub(r'["\\]', " ", t).strip()


def initials_name(s: str) -> str:
    """'Polanyi K' (PubMed style) -> 'Polanyi, K'; display names go through name_to_canon."""
    s = s.strip().rstrip(".")
    m = re.fullmatch(r"(\S+(?: \S+)?) ([A-Z]{1,4})", s)
    if m and "," not in s:
        return f"{m.group(1)}, {m.group(2)}"
    return name_to_canon(s)


def year_of(s) -> int | None:
    m = re.search(r"\b(1[0-9]{3}|20[0-9]{2})\b", str(s or ""))
    return int(m.group(1)) if m else None
