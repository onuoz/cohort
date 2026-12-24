"""Two people changing the same matching event at once.

An event is saved as one document with a version number. When somebody else saved first, what changed here since
the last read goes on top of their version, meeting by meeting. If both changed the same meeting, or the two sets
of changes together would double book someone, their schedule stays as it is and the caller says so."""
from __future__ import annotations

import copy
import json

from programs import merge3

LISTS = ("meetings", "parked", "polish")


def _pack(x: dict) -> str:   # one meeting is one value: it is never put together from two people's halves
    return json.dumps(x, sort_keys=True, default=str)


def pack(sched: dict) -> dict:
    """Lists of meetings, unplaced meetings and polishing -> one dict keyed by who meets whom."""
    out = {}
    for x in sched.get("parked") or []:
        out[f"m|{x['startup']}|{x['host']}"] = _pack({"on": False, **x})
    for x in sched.get("meetings") or []:
        out[f"m|{x['startup']}|{x['host']}"] = _pack({"on": True, **x})
    for x in sched.get("polish") or []:
        out[f"p|{x['startup']}|{x['day']}"] = _pack({k: v for k, v in x.items() if k != "n"})   # n is counted again
    return out


def unpack(d: dict) -> dict:
    out = {k: [] for k in LISTS}
    for key, v in d.items():
        x = json.loads(v)
        if key.startswith("p|"):
            out["polish"].append(x)
        else:
            out["meetings" if x.pop("on") else "parked"].append(x)
    for k in LISTS:
        out[k].sort(key=lambda x: (x["day"], x["k"], x.get("table") or 0, x["startup"], x.get("host") or ""))
    seen: dict = {}
    for p in out["polish"]:
        p["n"] = seen[p["startup"]] = seen.get(p["startup"], 0) + 1
    return out


def double_booked(sched: dict) -> set:
    """(what, name, slot) for every startup, partner or table that is taken twice in one slot."""
    seen, bad = set(), set()
    for m in sched.get("meetings") or []:
        for key in (("s", m["startup"], m["k"]), ("h", m["host"], m["k"]), ("t", m["table"], m["k"])):
            (bad if key in seen else seen).add(key)
    for p in sched.get("polish") or []:
        key = ("s", p["startup"], p["k"])
        (bad if key in seen else seen).add(key)
    return bad


def merge_schedule(base: dict, mine: dict, theirs: dict) -> dict | None:
    """The schedule with both sets of changes, or None when they do not go together."""
    got, clash = merge3(pack(base), pack(mine), pack(theirs))
    if clash:
        return None
    out = unpack(got)
    if double_booked(out) - double_booked(mine) - double_booked(theirs):
        return None
    return out


def merge_event(base: dict, mine: dict, theirs: dict) -> tuple[dict, bool]:
    """Whole event documents. Returns (document, True if something of ours had to give way)."""
    split = [({k: v for k, v in d.items() if k != "result"}, d.get("result")) for d in (base, mine, theirs)]
    out, clash = merge3(*(x[0] for x in split))
    rb, rm, rt = (x[1] for x in split)
    lost = bool(clash)
    if rm == rb:
        res = rt
    elif rt == rb:
        res = rm
    elif rb and rm and rt:
        sched = merge_schedule(rb, rm, rt)
        lost = lost or sched is None
        res = copy.deepcopy(rt)
        if sched is not None:
            res.update(sched)
    else:                      # one of us made or removed the whole schedule
        res, lost = rt, True
    return {**out, "result": res}, lost
