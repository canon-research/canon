"""Person-name parsing and normalisation."""
import re
import unicodedata

PARTICLES = {"de", "da", "di", "del", "della", "van", "von", "der", "den", "du", "la", "le", "ter", "ten", "dos"}
ROLE_RE = re.compile(r",?\s*\b(?:eds?|trans|tr|comp|ed\. by)\.?$", re.I)


def fold(s: str) -> str:
    s = unicodedata.normalize("NFKD", s)
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"[^a-z\- ]", "", s.lower()).strip()


def clean_name(raw: str) -> str:
    s = raw.strip().strip(",.;:").strip()
    s = re.sub(r"^(?:see also|see|cf\.|compare|also|on this(?: point)?,? see|e\.g\.,?|and)\s+", "", s, flags=re.I)
    prev = None
    while prev != s:
        prev = s
        s = ROLE_RE.sub("", s).strip().strip(",").strip()
    return s


def parse_name(raw: str) -> tuple[str, str] | None:
    """Return (surname, given) from 'Karl Polanyi', 'Polanyi, Karl', 'R. H. Tawney' or 'Polanyi'."""
    s = clean_name(raw)
    if not s or len(s) > 80 or not re.match(r"[A-ZÀ-Þ]", s):
        return None
    s = re.sub(r"(?:'s|’s|'|’)$", "", s)
    s = re.sub(r",?\s+(?:Jr|Sr|III|II)\.?$", "", s)
    if "," in s:
        sur, _, giv = s.partition(",")
        sur, giv = sur.strip(), giv.strip()
    else:
        toks = s.split()
        if len(toks) == 1:
            sur, giv = toks[0], ""
        else:
            i = len(toks) - 1
            while i > 1 and toks[i - 1].lower() in PARTICLES:
                i -= 1
            sur, giv = " ".join(toks[i:]), " ".join(toks[:i])
    sur = sur.strip(" .")
    if not sur or len(sur.split()) > 4 or not re.match(r"[A-ZÀ-Þa-z]", sur):
        return None
    # surnames must look like names: start upper (allow particles) and contain no digits
    if re.search(r"\d", sur + giv):
        return None
    return sur, giv


def first_given(given: str) -> str:
    """'Karl' -> 'karl', 'R. H.' -> 'r', 'E.P.' -> 'e'."""
    toks = re.split(r"[\s.]+", fold(given.replace("-", " ")))
    return next((t for t in toks if t), "")


def person_key(surname: str, given: str) -> str:
    return f"{fold(surname)}|{first_given(given)}"


def compatible(a: str, b: str) -> bool:
    """Two first given names can be the same person: equal, or one is the other's initial."""
    if not a or not b:
        return False
    if len(a) == 1 or len(b) == 1:
        return a[0] == b[0]
    return a == b


def display_name(surname: str, given: str) -> str:
    if re.search(r"(?:^|[\s.])[A-Z]$", given):
        given += "."  # 'E. P' -> 'E. P.'
    return f"{surname}, {given}" if given else surname


def split_people(raw: str) -> list[str]:
    """'Karl Marx and Friedrich Engels' -> two names. Keeps 'Polanyi, Karl' intact."""
    raw = clean_name(raw)
    parts = re.split(r"\s+(?:and|&)\s+", raw)
    return [p for p in parts if p.strip()]
