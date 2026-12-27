"""When somebody can come, read from the words people put in a list: "오후만", "둘째 날 불참", "1/7 오전", "14:00~17:00",
"after 10am". read() never guesses: with one word left that it does not know, or a text that can mean two things, the
answer is None and a person has to read it. No Streamlit in here; tools/check_hours.py holds the examples."""
from __future__ import annotations

import re
from datetime import date

_AP = "오전|오후|아침|낮|저녁|am|pm"
_WEEK = "월화수목금토일"
_WEEK_EN = "mon tue wed thu fri sat sun".split()
_MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split()
_NTH = {"첫": 0, "둘": 1, "셋": 2, "넷": 3, "다섯": 4, "first": 0, "second": 1, "third": 2, "fourth": 3}

# What a text is made of, tried in this order at every place. The letter is what the word stands for:
# D days, w a weekday, T a time, H hours, R "from here to there", F "from then on", U "until then" (f and u stand before
# what they belong to), N no, n no before its day, Y yes, A all day, P "as for", C the next statement
_WORDS = [(k, re.compile(p)) for k, p in (
    ("D", r"20\d\d\s*[./년]\s*(?P<mo>\d{1,2})\s*[./월]\s*(?P<d>\d{1,2})(?:\s*일|\.)?"),
    ("D", r"(?P<mo>\d{1,2})\s*월\s*(?P<d>\d{1,2})\s*일"),
    ("D", rf"(?P<mon>{'|'.join(_MONTHS)})[a-z]*\.?\s*(?P<d>\d{{1,2}})(?:st|nd|rd|th)?(?![\d:])"),
    ("D", r"(?P<n>\d{1,2})\s*(?P<to>[~,])\s*(?P<n2>\d{1,2})\s*일차"),
    ("D", r"(?P<d>\d{1,2})\s*(?P<to>[~,])\s*(?P<d2>\d{1,2})\s*일(?!차)"),
    ("D", r"(?P<n>\d{1,2})\s*일차"),
    ("D", r"d(?:ay)?\s*(?P<n>\d{1,2})(?!\d)"),
    ("D", r"(?P<nth>첫|둘|셋|넷|다섯|first|second|third|fourth)(?:째)?\s*(?:날|day)"),
    ("D", r"(?P<last>마지막\s*날|last day)"),
    ("H", rf"(?:(?P<ap>{_AP})\s*)?(?P<h>\d{{1,2}})\s*~\s*(?P<h2>\d{{1,2}})\s*(?:시(?!간)|(?P<ap2>am|pm)(?![a-z]))"),
    ("T", rf"(?:(?P<ap>{_AP})\s*)?(?P<h>\d{{1,2}}):(?P<mi>\d\d)(?!\d)(?:\s*(?P<ap2>am|pm)(?![a-z]))?"),
    ("T", rf"(?:(?P<ap>{_AP})\s*)?(?P<h>\d{{1,2}})\s*시(?!간)(?:\s*(?P<mi>\d{{1,2}})\s*분|\s*(?P<half>반))?"),
    ("T", r"(?P<h>\d{1,2})\s*(?P<ap>am|pm)(?![a-z])"),
    ("T", r"(?P<noon>정오|noon)"),
    ("D", r"(?P<mo>\d{1,2})\s*/\s*(?P<d>\d{1,2})(?!\d)"),
    ("D", r"(?P<d>\d{1,2})\s*(?:일(?!차)|st|nd|rd|th)"),
    ("w", rf"\(\s*(?P<wd>[{_WEEK}])\s*\)|(?P<wd2>[{_WEEK}])요일"),
    ("w", r"(?P<wd_en>mon|tue|wed|thu|fri|sat|sun)(?:s|r|rs|day|sday|nesday|rsday|urday)?(?![a-z])"),
    ("H", r"(?P<am>오전|아침|mornings?|am(?![a-z]))"),
    ("H", r"(?P<pm>오후|afternoons?|pm(?![a-z]))"),
    ("N", r"불참|불가능|불가|제외|빼고|안\s*(?:됨|돼요|됩니다)|못\s*(?:옴|와요|갑니다|가요)|not available|unavailable|absent"),
    ("n", r"(?:except|without|not|no)(?![a-z])"),
    ("f", r"(?:from|after|since)(?![a-z])"),
    ("u", r"(?:until|till|before)(?![a-z])"),
    ("F", r"이후|부터|onwards?"),
    ("U", r"이전|전까지|까지|전(?![가-힣])"),
    ("A", r"하루\s*종일|종일|풀타임|전일|양일|전부|전체|모두|매일|항상|언제든지?|언제나|상시|상관\s*없음|제한\s*없음|"
          r"(?:all|full)(?: days?)?(?![a-z])|any ?time|always|every ?day"),
    ("R", r"~|to(?![a-z])"),
    ("C", r"[,;/|\n·&+]|그리고|및|and(?![a-z])"),
    ("Y", r"가능(?:합니다|해요|함)?|참석|참가|만(?![가-힣])|only|ok(?![a-z])|available"),
    ("P", r"[은는](?![가-힣])"),
    ("", r"[\s().]+|에만|에는|에|로|하고|시간대?(?![가-힣])|정도|쯤|경(?![가-힣])|입니다|이에요|예요|(?:on|at|the|in|for)(?![a-z])"),
)]


class _Unclear(Exception):
    pass


def read(text: str, days: list[date | None], start: int, end: int, noon: tuple[int, int]) -> dict | None:
    """What a text says about an event with these days, open from `start` to `end` (minutes since midnight), whose
    morning ends and afternoon begins at `noon`. Gives {"days": [indexes], "from": minutes or None, "until": the same,
    "blocked": [(day or None for all, from, until)]}, with no days when they do not come, or None: not readable."""
    try:
        said = _statements(_spans(_words(text, days, start, end, noon), len(days), end))
        return _table(_free(said, len(days)), start, end) if said else None
    except _Unclear:
        return None


def _words(text: str, days: list, start: int, end: int, noon: tuple[int, int]) -> list[tuple]:
    """The text as (letter, value)."""
    t = re.sub(r"(20\d\d)-(\d{1,2})-(\d{1,2})", r"\1.\2.\3", str(text).lower())
    t = re.sub("[〜∼–—-]", "~", t)

    def dated(test) -> set:
        return {k for k, d in enumerate(days) if d and test(d)}

    def clock(h, mi=0, half=None) -> int:
        m = int(h) * 60 + int(mi or 0)
        if int(h) > 24 or int(mi or 0) > 59 or half and int(h) > 12:
            raise _Unclear
        if half:
            return m + 720 if m < 720 and (half in ("오후", "저녁", "pm") or half == "낮" and m < 600) else m
        return m + 720 if m < start and m + 720 <= end else m       # "2시" at an event from 9 to 17

    def value(k: str, g: dict):
        has = g.get
        if k == "w":
            wd = _WEEK_EN.index(g["wd_en"]) if has("wd_en") else _WEEK.index(has("wd") or g["wd2"])
            return dated(lambda x: x.weekday() == wd)
        if k == "D":
            if has("nth") or has("last"):
                ds = {_NTH[g["nth"]] if has("nth") else len(days) - 1}
            elif has("n"):
                ds = {int(g["n"]) - 1} | ({int(g["n2"]) - 1} if has("n2") else set())
            elif has("mo") or has("mon"):
                mo = int(g["mo"]) if has("mo") else _MONTHS.index(g["mon"]) + 1
                ds = dated(lambda x: (x.month, x.day) == (mo, int(g["d"])))
            else:
                ds = dated(lambda x: x.day == int(g["d"]))
                more = dated(lambda x: x.day == int(g["d2"])) if has("d2") else ds
                ds = ds | more if ds and more else set()
            return set(range(min(ds), max(ds) + 1)) if ds and has("to") == "~" else ds
        if k == "T":
            return 720 if has("noon") else clock(g["h"], 30 if has("half") else has("mi"), has("ap") or has("ap2"))
        if k == "H" and has("h"):
            b = clock(g["h2"], half=has("ap2") or (g["ap"] if has("ap") and int(g["h2"]) > int(g["h"]) else None))
            a = clock(g["h"], half=has("ap") or has("ap2"))
            return _between(a if a < b or has("ap") else clock(g["h"]), b, end)
        return (0, noon[0]) if has("am") else (noon[1], 1440) if has("pm") else None

    out, i = [], 0
    while i < len(t):
        k, m = next(((k, m) for k, r in _WORDS if (m := r.match(t, i))), (None, None))
        if m is None:
            raise _Unclear
        i = m.end()
        if k:
            out.append((k, value(k, m.groupdict())))
            if k in "Dw" and not (out[-1][1] and out[-1][1] <= set(range(len(days)))):
                raise _Unclear              # not a day of this event
    return out


def _between(a: int, b: int, end: int) -> tuple:
    b = b + 720 if b <= a and b + 720 <= max(end, 1080) else b      # "오후 2시~6시"
    if b <= a:
        raise _Unclear
    return a, b


def _spans(ws: list[tuple], n: int, end: int) -> list[tuple]:
    """Days and times taken together with the small words around them. "h" are hours with one open end."""
    def days(a: set | None, b: set | None) -> set:
        lo, hi = min(a) if a else 0, max(b) if b else n - 1
        if hi < lo:
            raise _Unclear
        return set(range(lo, hi + 1))

    def first(v, k):
        return next(x for c, x in v if c == k)

    def last(v, k):
        return next(x for c, x in reversed(v) if c == k)
    rules = (
        ("Dw|wD", lambda v: ("D", v[0][1] & v[1][1])),
        ("w", lambda v: ("D", v[0][1])),
        ("DF*RDU*|DF+DU+|fD[Ru]D", lambda v: ("D", days(first(v, "D"), last(v, "D")))),
        ("fD|DF+|DR(?=C|$)", lambda v: ("D", days(first(v, "D"), None))),
        ("uD|DU+|(?<![DTH])RD", lambda v: ("D", days(None, first(v, "D")))),
        ("TF*RTU*|TF+TU+|fT[Ru]T", lambda v: ("H", _between(first(v, "T"), last(v, "T"), end))),
        ("fT|TF+|TR(?=[CY]|$)", lambda v: ("h", (first(v, "T"), 1440))),
        ("uT|TU+|RT", lambda v: ("h", (0, first(v, "T")))),
        ("HF+|fH", lambda v: ("h", (first(v, "H")[0], 1440))),
        ("HU+|uH", lambda v: ("h", (0, first(v, "H")[1]))),
    )
    for rule, make in rules:
        i = 0
        while m := re.compile(rule).search("".join(k for k, _ in ws), i):
            ws = [*ws[:m.start()], make(ws[m.start():m.end()]), *ws[m.end():]]
            i = m.start() + 1
    if any(k in "TRFUfu" or k == "D" and not v for k, v in ws):
        raise _Unclear                      # a bare "10시": from then on, until then, or only then?
    return ws


def _statements(ws: list[tuple]) -> list[dict]:
    """Which days and which hours go together, and whether it is a yes or a no."""
    out = [{}]
    for k, v in ws:
        new = k == "C" or k == "n" and out[-1].get("said") or k in "DHhA" and out[-1].get("done")
        if new:
            out.append({})
        p = out[-1]
        if k == "D":
            if "days" in p and "hours" in p:
                raise _Unclear
            p["days"] = p.get("days", set()) | v
        elif k in "Hh":
            if "hours" in p:
                raise _Unclear
            p["hours"], p["open"] = v, k == "h"
        elif k == "P":
            p["as_for"] = True
        elif k in "nN":
            p["no"] = True
        elif k == "Y":
            p["yes"] = True
        if k in "DHhA":
            p["said"] = True
            p["all"] = p.get("all") or k == "A"
        elif k in "NY":
            p["done"] = p.get("said", False)
    return [p for p in out if p.get("said") or p.get("no")] or [p for p in out if p.get("yes")][:1]


def _free(said: list[dict], n: int) -> dict[int, list]:
    """day -> the hours somebody is there, from all statements together."""
    every, whole = set(range(n)), (0, 1440)
    yes, no = [p for p in said if not p.get("no")], [p for p in said if p.get("no")]
    dated = [p for p in yes if "days" in p]
    if dated:
        named = set().union(*(p["days"] for p in dated))
        if len(dated) < len(yes) or named != every and any(p.get("as_for") or p.get("open") for p in dated):
            raise _Unclear                  # "7일은 오후만", "7일 15시까지": and the other days?
        if any("hours" in p for p in dated) and any(not (p.keys() & {"hours", "done"} or p["all"]) for p in dated):
            raise _Unclear                  # "6일, 7일 오전만": the morning of both?
        free = {d: _join([p.get("hours", whole) for p in dated if d in p["days"]]) for d in named}
    else:
        hs = [p.get("hours", whole) for p in yes] or [whole]
        if len(hs) == 2 and all(p.get("open") for p in yes) and max(a for a, _ in hs) < min(b for _, b in hs):
            hs = [(max(a for a, _ in hs), min(b for _, b in hs))]       # "10시 이후, 15시 이전"
        free = {d: _join(hs) for d in every}
    for p in no:
        if not p.get("said"):
            if len(said) > 1:
                raise _Unclear
            return {}
        a, b = p.get("hours", whole)
        for d in p.get("days", every) & free.keys():
            free[d] = [x for lo, hi in free[d] for x in ((lo, min(hi, a)), (max(lo, b), hi)) if x[1] > x[0]]
    return free


def _join(hs: list) -> list:
    out = []
    for a, b in sorted(hs):
        if out and a <= out[-1][1]:
            out[-1] = (out[-1][0], max(b, out[-1][1]))
        else:
            out.append((a, b))
    return out


def _table(free: dict[int, list], start: int, end: int) -> dict:
    """In the terms of the participant table: days, from, until, and what is blocked in between."""
    there = {d: tuple((max(a, start), min(b, end)) for a, b in hs if min(b, end) > max(a, start)) for d, hs in free.items()}
    there = {d: hs for d, hs in there.items() if hs}
    out, kinds = {"days": sorted(there), "from": None, "until": None, "blocked": []}, set(there.values())
    if len(kinds) == 1:
        hs = next(iter(kinds))
        a, b = hs[0][0], hs[-1][1]
        return {**out, "from": a if a > start else None, "until": b if b < end else None,
                "blocked": [(None, x[1], y[0]) for x, y in zip(hs, hs[1:])]}
    for d in out["days"]:
        edges = [start, *(x for h in there[d] for x in h), end]
        out["blocked"] += [(d, a, b) for a, b in zip(edges[::2], edges[1::2]) if b > a]
    return out
