"""
Cohort
======
Accelerator programs in one place: program stages and deadlines, the company directory, intake interviews,
KPIs, proposals and reports as 한글 (.hwpx) files, and optimal conflict-free 1:1 business matching schedules
(startup x investor/corporate meetings, Google OR-Tools CP-SAT).

Run locally:   streamlit run app.py
"""
from __future__ import annotations

import copy
import hashlib
import io
import json
import logging
import math
import os
import uuid
import re
import time as _time
import traceback
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass, field, replace
from datetime import date, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
import streamlit as st
import streamlit.components.v1 as components
import importlib


def _fresh(names: tuple) -> None:
    """Streamlit Cloud reruns app.py after a push but can keep its old copy of a module app.py imports: load a
    module again when its file is newer than that copy, and then the modules after it, which use it."""
    stale = False
    for name in names:
        mod = importlib.import_module(name)
        try:
            mt = os.path.getmtime(mod.__file__)
        except (OSError, TypeError):
            continue
        if stale or getattr(mod, "_src_mtime", mt) != mt:
            mod = importlib.reload(mod)
            stale = True
        mod._src_mtime = mt


_fresh(("i18n", "ui", "company", "store", "docgen", "ai", "reportcheck", "finalreport", "finalview", "sides", "programs", "people",
        "eventmerge", "planner", "hours"))   # dependencies first

from i18n import COL_LABELS, DIR_LABELS, LANGS, SUMMARY_KO, T, lang   # noqa: E402
from store import Store   # noqa: E402
import company   # noqa: E402
import ai   # noqa: E402
import docgen   # noqa: E402
import people   # noqa: E402
import programs   # noqa: E402
import eventmerge   # noqa: E402
import hours   # noqa: E402
import planner   # noqa: E402
import ui   # noqa: E402
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.cell.rich_text import CellRichText, TextBlock
from openpyxl.cell.text import InlineFont
from openpyxl.formatting.rule import CellIsRule, DataBarRule, FormulaRule
from openpyxl.styles.colors import Color
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

# --------------------------------------------------------------------------------------
# Constants
# --------------------------------------------------------------------------------------
APP_TITLE = "Cohort"
BRAND = Path(__file__).parent / "static" / "brand"
LOCAL = components.declare_component("bizmatch_local", path=str(Path(__file__).parent / "local"))
SUMMARY = components.declare_component("bizmatch_summary", path=str(Path(__file__).parent / "summary"))
ONSITE = components.declare_component("bizmatch_onsite", path=str(Path(__file__).parent / "onsite"))
BOARD = components.declare_component("bizmatch_board", path=str(Path(__file__).parent / "board"))
STATUSES = ["Scheduled", "Ongoing", "Done", "No-Show"]
STATUS_CHOICES = ["Auto"] + STATUSES
LOCK_STATUSES = {"Ongoing", "Done", "No-Show"}
HOST_TYPES = ["Investor", "Corporate", "Agency", "Mentor", "Other"]
OUTREACH = ["", "Contacted", "Replied", "Meeting set", "On hold"]
OUTREACH_KO = {"": "미연락", "Contacted": "연락함", "Replied": "회신 받음", "Meeting set": "미팅 확정", "On hold": "보류"}
OUTREACH_EN = {"": "Not contacted"}


def outreach_label(v: str) -> str:
    return (OUTREACH_KO if lang() == "ko" else OUTREACH_EN).get(v or "", v)
PACKING = ("block", "front", "soft")   # a partner's meetings on a day: in a row, in a row from its first round, gaps allowed
MORE = (0, 10, 20, 30, 50)              # % more meetings for a priority startup
STARTUP_COLS = ["Name", "Presenter", "Domain", "Days", "Available From", "Available Until",
                "Blocked Times", "Priority", "Pitch Polishing", "Max Meetings"]
DEFAULT_NAMES = {"session": "Session", "time": "Time Slot", "table": "Table", "status": "Status",
                 "polish": "POLISHING SCHEDULE", "waiting": "WAITING LIST"}
ABSENT_WORDS = ("none", "no", "absent", "not here", "not attending", "cancelled", "canceled",
                "x", "dropped", "withdrawn", "불참", "미참석", "취소", "없음")
HOST_COLS = ["Name", "Contact", "Type", "Days", "Available From", "Available Until",
             "Blocked Times", "Only Domains", "Preferred Domains", "Excluded Domains", "Max Meetings"]
TIMEZONES = ["Asia/Singapore", "Asia/Seoul", "Asia/Tokyo", "Asia/Hong_Kong", "Asia/Shanghai",
             "Asia/Jakarta", "Asia/Bangkok", "Asia/Kolkata", "Asia/Dubai", "Europe/London",
             "Europe/Berlin", "America/New_York", "America/Los_Angeles", "UTC"]
TZ_HINT = {"America/Los_Angeles": "America/Los_Angeles (Las Vegas, CES)", "America/New_York": "America/New_York (Boston, NYC)",
           "Asia/Seoul": "Asia/Seoul (Seoul)", "Asia/Singapore": "Asia/Singapore (Singapore)"}
TIME_VALID = r"^$|^([01]?\d|2[0-4])[:.][0-5]\d$"
TIME_RE = re.compile(r"^(\d{1,2})[:.](\d{2})(?::\d{2})?$")
RANGE_RE = re.compile(
    r"^(?P<day>.*?)\s*(?P<a>\d{1,2}[:.]\d{2})\s*(?:-|–|to)\s*(?P<b>\d{1,2}[:.]\d{2})$", re.I)


def outreach_dot(v: str) -> str:
    """Where a contact stands, as a coloured dot and the word."""
    return ui.dot(outreach_label(v), {"Contacted": "blue", "Replied": "orange", "Meeting set": "green"}.get(v, ""))


# --------------------------------------------------------------------------------------
# Parsing helpers
# --------------------------------------------------------------------------------------
def is_blank(v) -> bool:
    if v is None:
        return True
    try:
        if pd.isna(v):
            return True
    except (TypeError, ValueError):
        pass
    return str(v).strip().lower() in ("", "nan", "none", "nat", "<na>", "-")


def to_min(v) -> int | None:
    """'14:30' / time(14,30) / '14.30' -> minutes since midnight."""
    if is_blank(v):
        return None
    if isinstance(v, (time, datetime)):
        return v.hour * 60 + v.minute
    s = str(v).strip()
    m = TIME_RE.match(s)
    if not m:
        raise ValueError(T("e_time", v=s))
    h, mi = int(m.group(1)), int(m.group(2))
    if h > 24 or mi > 59 or (h == 24 and mi):
        raise ValueError(T("e_time", v=s))
    return h * 60 + mi


def fmt(m: float) -> str:
    """Minutes since midnight -> 'HH:MM' (or 'HH:MM:SS' when a gap has seconds)."""
    t = int(round(m * 60))
    h, rem = divmod(t, 3600)
    mi, sec = divmod(rem, 60)
    return f"{h:02d}:{mi:02d}" + (f":{sec:02d}" if sec else "")


def tstr(v) -> str:
    """Normalise any time-like cell to 'HH:MM' text (or '')."""
    try:
        m = to_min(v)
    except ValueError:
        return str(v)
    return "" if m is None else fmt(m)


def split_list(v) -> list[str]:
    if is_blank(v):
        return []
    return [t.strip() for t in re.split(r"[;,/|\n]+", str(v)) if t.strip()]


def norm(t: str) -> str:
    return re.sub(r"\s+", " ", str(t).strip().lower())


def to_bool(v) -> bool:
    if is_blank(v):
        return False
    if isinstance(v, bool):
        return v
    return norm(v) in ("true", "yes", "y", "1", "x", "o", "priority", "✓", "v")


def to_int(v) -> int | None:
    if is_blank(v):
        return None
    try:
        n = int(float(v))
    except (TypeError, ValueError):
        raise ValueError(T("e_number", v=v))
    return n if n > 0 else None


def parse_days(v, labels: list[str]) -> frozenset[int]:
    """Blank/All -> every day. 'Not here'/'None' -> no day. Accepts 'Day 2', '2', '1,2' or a day label."""
    if isinstance(v, str) and norm(v) in ABSENT_WORDS:
        return frozenset()
    if is_blank(v) or norm(v) in ("all", "any", "both", "every day", "전체", "모두", "전일", "양일"):
        return frozenset(range(len(labels)))
    if norm(v) in ABSENT_WORDS:
        return frozenset()
    out = set()
    lab = {norm(l): i for i, l in enumerate(labels)}
    for tok in re.split(r"[;,/|&+]+|\band\b", str(v)):
        t = norm(tok)
        if not t:
            continue
        if t in lab:
            out.add(lab[t])
            continue
        m = re.fullmatch(r"(?:day\s*|d)?(\d+)(?:\s*일차|\s*일)?", t)
        if m and 1 <= int(m.group(1)) <= len(labels):
            out.add(int(m.group(1)) - 1)
            continue
        raise ValueError(T("e_day", v=tok.strip()))
    return frozenset(out)


def parse_blocked(v, labels: list[str]) -> tuple:
    """'Day 1 14:00-15:00; 16:20-16:40' -> ((0, 840, 900), (None, 980, 1000))."""
    out = []
    for item in split_list(v):
        m = RANGE_RE.match(item)
        if not m:
            raise ValueError(T("e_blocked", v=item))
        a, b = to_min(m.group("a")), to_min(m.group("b"))
        if b <= a:
            raise ValueError(T("e_ends", v=item))
        day = m.group("day").strip()
        if day:
            for d in parse_days(day, labels):
                out.append((d, a, b))
        else:
            out.append((None, a, b))
    return tuple(out)


# --------------------------------------------------------------------------------------
# Domain model
# --------------------------------------------------------------------------------------
@dataclass
class EventConfig:
    name: str = "Business Matching"
    days: list = field(default_factory=lambda: [{"label": "Day 1", "date": ""}])
    start: int = 600
    end: int = 1020
    interval: int = 20
    buffer: int = 0
    lunch_start: int | None = 720
    lunch_end: int | None = 780
    tables: int = 6
    tz: str = "Asia/Singapore"
    sessions: list = field(default_factory=list)      # [{"name": "Session A", "start": 600, "end": 720}]
    pol_days: list = field(default_factory=list)      # day indexes with pitch polishing
    pol_start: int | None = None
    pol_end: int | None = None
    pol_cap: int = 1                                  # startups polished at the same time
    names: dict = field(default_factory=dict)         # custom column names for the schedule

    @property
    def labels(self) -> list[str]:
        return [d["label"] for d in self.days]

    def has_lunch(self) -> bool:
        return (self.lunch_start is not None and self.lunch_end is not None
                and self.lunch_end > self.lunch_start
                and self.lunch_start < self.end and self.lunch_end > self.start)

    def day_date(self, d: int) -> date | None:
        v = self.days[d].get("date") if d < len(self.days) else None
        if not v:
            return None
        try:
            return date.fromisoformat(str(v)[:10])
        except ValueError:
            return None

    def day_title(self, d: int) -> str:
        dd = self.day_date(d)
        return f"{self.days[d]['label']}" + (f" · {dd.strftime('%a %d %b %Y')}" if dd else "")

    def nm(self, key: str) -> str:
        return (self.names or {}).get(key) or DEFAULT_NAMES[key]

    def day_short(self, d: int) -> str:
        dd = self.day_date(d)
        return dd.strftime("%d %b") if dd else self.days[d]["label"]

    def session_list(self) -> list[dict]:
        if self.sessions:
            return sorted(self.sessions, key=lambda x: x["start"])
        if self.has_lunch():
            return [{"name": "Session A", "start": self.start, "end": self.lunch_start},
                    {"name": "Session B", "start": self.lunch_end, "end": self.end}]
        return [{"name": "Session A", "start": self.start, "end": self.end}]

    def session_of(self, start: int) -> int:
        for i, x in enumerate(self.session_list()):
            if x["start"] <= start < x["end"]:
                return i
        return -1

    def polish_ok(self, sl: "Slot") -> bool:
        return (sl.day in self.pol_days and (self.pol_start is None or sl.start >= self.pol_start)
                and (self.pol_end is None or sl.end <= self.pol_end))


def parse_sessions(v) -> list[dict]:
    """'Session A 10:00-12:00; Session B 13:00-15:00' -> list of sessions."""
    out = []
    for i, item in enumerate(split_list(v)):
        m = RANGE_RE.match(item)
        if not m:
            raise ValueError(T("e_session", v=item))
        a, b = to_min(m.group("a")), to_min(m.group("b"))
        if b <= a:
            raise ValueError(T("e_ends", v=item))
        out.append({"name": m.group("day").strip() or f"Session {chr(65 + i)}", "start": a, "end": b})
    return out

@dataclass(frozen=True)
class Slot:
    k: int        # global index
    day: int
    idx: int      # index within the day
    start: int
    end: int


@dataclass(frozen=True)
class Party:
    name: str
    role: str                     # "startup" | "host"
    days: frozenset
    frm: int | None = None
    until: int | None = None
    blocked: tuple = ()
    max_m: int | None = None
    domains: frozenset = frozenset()   # startups
    excluded: frozenset = frozenset()  # hosts: never these tags
    only: frozenset = frozenset()      # hosts: only startups with one of these tags
    prefer: frozenset = frozenset()    # hosts: rather startups with these tags
    only_text: str = ""
    prefer_text: str = ""
    priority: bool = False
    kind: str = ""                     # host type
    contact: str = ""                  # host contact person
    domain_text: str = ""
    polish: bool = True                # startup takes part in pitch polishing
    presenter: str = ""                # startup person who pitches / attends

    @property
    def absent(self) -> bool:
        return not self.days

    def available(self, sl: Slot) -> bool:
        if sl.day not in self.days:
            return False
        if self.frm is not None and sl.start < self.frm:
            return False
        if self.until is not None and sl.end > self.until:
            return False
        for d, a, b in self.blocked:
            if (d is None or d == sl.day) and sl.start < b and sl.end > a:
                return False
        return True


def host_label(h) -> str:
    """'Raymond · Focus Tech' when a contact person is set."""
    if isinstance(h, str):
        return h
    return f"{h.contact} · {h.name}" if h.contact else h.name


def _tok(tag: str) -> frozenset:
    return frozenset(re.findall(r"[0-9a-z가-힣]+", tag.lower()))


def tags_hit(wanted, have) -> bool:
    """True when any wanted tag matches any of the startup's tags. 'AI' matches 'AI', 'AI/ML' and 'Gen AI',
    'B2C' matches 'B2C' and 'B2C Commerce' (every word of the wanted tag must appear in the startup tag)."""
    for w in wanted:
        wt = _tok(w)
        for h in have:
            if w == h or (wt and wt <= _tok(h)):
                return True
    return False


def compatible(s: Party, h: Party) -> bool:
    if h.excluded and tags_hit(h.excluded, s.domains):
        return False
    return not h.only or tags_hit(h.only, s.domains)


def mismatch(s: Party, h: Party) -> list | None:
    """Why a startup falls outside a partner's domain rules: ["ex", tags] or ["only", tags], else None."""
    if h.excluded and tags_hit(h.excluded, s.domains):
        raw = [t.strip() for t in s.domain_text.split(",") if t.strip()]
        return ["ex", ", ".join(t for t in raw if tags_hit(h.excluded, {norm(t)})) or ", ".join(sorted(h.excluded))]
    if h.only and not tags_hit(h.only, s.domains):
        return ["only", h.only_text]
    return None


def prefers(h: Party, s: Party) -> bool:
    return bool(h.prefer) and tags_hit(h.prefer, s.domains)


@dataclass
class Meeting:
    day: int
    k: int
    start: int
    end: int
    startup: str
    host: str
    table: int = 0
    lock: bool = False     # moved by hand: kept when the schedule is generated again

    @property
    def mid(self) -> str:
        """Stable id. A startup and a host meet at most once, so the pair identifies the meeting."""
        return f"{self.startup}|{self.host}"


@dataclass
class Polish:
    day: int
    k: int
    start: int
    end: int
    startup: str
    n: int = 1          # 1 = first polishing session for this startup, 2 = second, ...

    @property
    def pid(self) -> str:
        return f"{self.startup}|D{self.day}"


def number_polish(polish: list[Polish]) -> list[Polish]:
    seen = defaultdict(int)
    for p in sorted(polish, key=lambda p: (p.k, p.startup)):
        seen[p.startup] += 1
        p.n = seen[p.startup]
    return sorted(polish, key=lambda p: (p.k, p.startup))


def build_slots(cfg: EventConfig) -> list[Slot]:
    out: list[Slot] = []
    if cfg.interval < 5 or cfg.end <= cfg.start:
        return out
    # work in whole seconds so gaps like 1 min 10 s add up exactly
    L, B = int(round(cfg.interval * 60)), int(round(max(0, cfg.buffer) * 60))
    end = int(cfg.end * 60)
    ls, le = (int(cfg.lunch_start * 60), int(cfg.lunch_end * 60)) if cfg.has_lunch() else (None, None)
    for d in range(len(cfg.days)):
        t, i = int(cfg.start * 60), 0
        while t + L <= end and len(out) < 5000:
            if ls is not None and t < le and t + L > ls:
                t = le
                continue
            out.append(Slot(len(out), d, i, t / 60, (t + L) / 60))
            i += 1
            t += L + B
    return out


def parse_parties(df: pd.DataFrame, role: str, labels: list[str]) -> tuple[list[Party], list[str]]:
    parties, errors, seen = [], [], set()
    what = T("startups" if role == "startup" else "hosts")
    for i, row in df.reset_index(drop=True).iterrows():
        name = "" if is_blank(row.get("Name")) else str(row.get("Name")).strip()
        if not name:
            if any(not is_blank(row.get(c)) for c in df.columns if c not in ("Priority",)):
                errors.append(T("e_no_name", what=what, n=i + 1))
            continue
        if norm(name) in seen:
            errors.append(T("e_twice", what=what, name=name))
            continue
        seen.add(norm(name))
        try:
            frm, until = to_min(row.get("Available From")), to_min(row.get("Available Until"))
            if frm is not None and until is not None and until <= frm:
                raise ValueError(T("e_until"))
            kw = dict(
                name=name, role=role,
                days=parse_days(row.get("Days"), labels),
                frm=frm, until=until,
                blocked=parse_blocked(row.get("Blocked Times"), labels),
                max_m=to_int(row.get("Max Meetings")),
            )
            if role == "startup":
                doms = split_list(row.get("Domain"))
                pv = row.get("Pitch Polishing")
                kw.update(domains=frozenset(norm(x) for x in doms),
                          priority=to_bool(row.get("Priority")), domain_text=", ".join(doms),
                          polish=True if is_blank(pv) else to_bool(pv),
                          presenter="" if is_blank(row.get("Presenter")) else str(row.get("Presenter")).strip())
            else:
                kind = "" if is_blank(row.get("Type")) else str(row.get("Type")).strip()
                kw.update(excluded=frozenset(norm(x) for x in split_list(row.get("Excluded Domains"))),
                          only=frozenset(norm(x) for x in split_list(row.get("Only Domains"))),
                          prefer=frozenset(norm(x) for x in split_list(row.get("Preferred Domains"))),
                          only_text=", ".join(split_list(row.get("Only Domains"))),
                          prefer_text=", ".join(split_list(row.get("Preferred Domains"))),
                          kind=kind or "Investor",
                          contact="" if is_blank(row.get("Contact")) else str(row.get("Contact")).strip())
            parties.append(Party(**kw))
        except ValueError as e:
            errors.append(f"{name}: {e}")
    return parties, errors


# --------------------------------------------------------------------------------------
# Schedule: people and times into the numbers of planner.py and back
# --------------------------------------------------------------------------------------
@dataclass
class SolveResult:
    meetings: list
    polish: list
    sure: bool             # nothing better exists
    wall: float
    dropped: list          # meetings that should have stayed and could not


def solve_schedule(cfg: EventConfig, slots: list[Slot], startups: list[Party], hosts: list[Party], packing: str = "block",
                   more: float = 0.2, stay: list[Meeting] = (), pinned: list[Meeting] = (), old: list[Meeting] = (),
                   polish_stay: list[Polish] = (), polish_old: list[Polish] = (), closed: set = frozenset(),
                   never: set = frozenset(), seconds: float = 10.0) -> SolveResult:
    """The schedule for these lists. `more`: how much larger the share of a priority startup is.
    stay    has taken place or carries a mark: stays whatever the lists say by now
    pinned  put there by hand: stays as long as both can come, also outside the domain rules
    old     the schedule so far: stays where nothing speaks against it
    closed  rounds (k) that have begun: nothing new goes there. never: pairs (mid) that are not planned again."""
    t0 = _time.time()
    s_ix, h_ix = {s.name: i for i, s in enumerate(startups)}, {h.name: i for i, h in enumerate(hosts)}
    k_ix, by_k = {(z.day, z.start): z.k for z in slots}, {z.k: z for z in slots}
    av_s, av_h = ([[z.k not in closed and p.available(z) for z in slots] for p in ps] for ps in (startups, hosts))

    def where(m: Meeting) -> tuple:
        return s_ix.get(m.startup), h_ix.get(m.host), k_ix.get((m.day, m.start))

    fixed, taken, dropped = {}, set(), []
    for always, ms in ((True, stay), (False, pinned)):
        for m in ms:
            s, h, k = e = where(m)
            keys = {("pair", s, h), ("s", s, k), ("h", h, k)}
            if e in fixed:
                continue
            if None in e or keys & taken or not (always or (startups[s].available(by_k[k]) and hosts[h].available(by_k[k]))):
                dropped.append(m)
            else:
                fixed[e] = m
                taken |= keys
    had = {e: m for e, m in ((where(m), m) for m in old) if None not in e}

    held = {}
    for p in polish_stay:
        s, k = s_ix.get(p.startup), k_ix.get((p.day, p.start))
        if s is not None and k is not None and ("s", s, k) not in taken:
            held[s, p.day] = k
    choice = {}
    for s, p in enumerate(startups):
        for d in cfg.pol_days if p.polish else []:
            ks = [z.k for z in slots if z.day == d and av_s[s][z.k] and cfg.polish_ok(z) and ("s", s, z.k) not in taken]
            if ks and (s, d) not in held:
                choice[s, d] = ks

    got, talks, sure = planner.plan(planner.Event(
        av_s=av_s, av_h=av_h, ok=[[compatible(s, h) and f"{s.name}|{h.name}" not in never for h in hosts] for s in startups],
        wish=[[prefers(h, s) for h in hosts] for s in startups], day=[z.day for z in slots], tables=cfg.tables,
        cap_s=[planner.MANY if s.max_m is None else s.max_m for s in startups],
        cap_h=[planner.MANY if h.max_m is None else h.max_m for h in hosts],
        weight=[1 + more if s.priority else 1.0 for s in startups], packing=packing, fixed=list(fixed), old=list(had),
        polish=choice, coaches=max(1, cfg.pol_cap), fixed_polish=[(s, k) for (s, _), k in held.items()],
        old_polish=[(s_ix[p.startup], k_ix[p.day, p.start]) for p in polish_old
                    if p.startup in s_ix and (p.day, p.start) in k_ix]), seconds)

    meetings = []
    for s, h, k in got:
        z, was = by_k[k], fixed.get((s, h, k)) or had.get((s, h, k))
        meetings.append(Meeting(z.day, k, z.start, z.end, startups[s].name, hosts[h].name, was.table if was else 0,
                                bool(was and was.lock)))
    assign_tables(meetings, cfg.tables)
    sessions = number_polish([Polish(by_k[k].day, k, by_k[k].start, by_k[k].end, startups[s].name) for s, k in talks])
    return SolveResult(meetings, sessions, sure, _time.time() - t0, dropped)


def assign_tables(meetings: list[Meeting], tables: int) -> None:
    """A table for each meeting without one, so that partners move as little as possible: for a partner's rounds in a row
    one table that is free all the time, best the one it had next to them or earlier that day, else the one that has
    been empty the longest."""
    busy, seats = {}, defaultdict(list)
    for m in sorted(meetings, key=lambda m: not m.lock):
        if not 1 <= m.table <= tables or (m.table, m.k) in busy:
            m.table = 0
        else:
            busy[m.table, m.k] = m.host
        seats[m.day, m.host].append(m)
    runs = []
    for (day, _), ms in seats.items():
        ms.sort(key=lambda m: m.k)
        run = []
        for m in ms:
            if m.table or (run and m.k != run[-1].k + 1):
                runs += [run] if run else []
                run = []
            if not m.table:
                run.append(m)
        runs += [run] if run else []
    for run in sorted(runs, key=lambda r: (r[0].k, -len(r))):
        while run:
            day, host, k0 = run[0].day, run[0].host, run[0].k
            mine = [m for m in seats[day, host] if m.table]
            near = {m.table for m in mine if m.k in (k0 - 1, run[-1].k + 1)}
            last = max((m for m in mine if m.k < k0), key=lambda m: m.k, default=None)

            def lasts(t: int) -> int:                     # for how many of these rounds the table is free
                return next((i for i, m in enumerate(run) if (t, m.k) in busy), len(run))

            def idle(t: int) -> int:                      # since when it has been empty
                return next((k0 - k for k in range(k0 - 1, -1, -1) if (t, k) in busy), 10 ** 6)
            free = [t for t in range(1, tables + 1) if lasts(t)]
            t = max(free, key=lambda t: (lasts(t), t in near, last is not None and t == last.table, idle(t), -t), default=0)
            part, run = run[:max(1, lasts(t))], run[max(1, lasts(t)):]
            for m in part:
                m.table = t
                busy[t, m.k] = host
    meetings.sort(key=lambda m: (m.k, m.table))


def validate(cfg: EventConfig, slots: list[Slot], startups: list[Party], hosts: list[Party],
             meetings: list[Meeting], packing: str, polish: list[Polish] = ()) -> list[tuple[str, str]]:
    """An independent look at every rule: (kind, what is wrong). kind: clash, or gap and note for what is allowed by hand."""
    issues = []
    S = {s.name: s for s in startups}
    H = {h.name: h for h in hosts}
    sl = {s.k: s for s in slots}

    def at(m) -> str:
        return f"{cfg.day_short(m.day)} {fmt(m.start)}"

    def clash(key: str, **kw) -> None:
        issues.append(("clash", T(key, **kw)))
    pairs, sk, hk, tk = set(), set(), set(), set()
    count_s, count_h = defaultdict(int), defaultdict(int)
    for m in meetings:
        s, h = S.get(m.startup), H.get(m.host)
        if not s or not h:
            clash("v_gone", a=m.startup, b=m.host)
            continue
        if (m.startup, m.host) in pairs:
            clash("v_pair", a=m.startup, b=m.host)
        pairs.add((m.startup, m.host))
        for key, bag, who in (((m.startup, m.k), sk, m.startup), ((m.host, m.k), hk, m.host)):
            if key in bag:
                clash("v_double", t=at(m), a=who)
            bag.add(key)
        if not 1 <= m.table <= cfg.tables or (m.table, m.k) in tk:
            clash("v_table", t=at(m), n=m.table)
        tk.add((m.table, m.k))
        if not (s.available(sl[m.k]) and h.available(sl[m.k])):
            clash("v_away", t=at(m), a=m.startup, b=m.host)
        if not compatible(s, h):
            issues.append(("note", T("v_rules", a=m.startup, b=m.host)))
        count_s[m.startup] += 1
        count_h[m.host] += 1
    psd, pcap = set(), defaultdict(int)
    for p in polish:
        s = S.get(p.startup)
        if not s or not s.available(sl[p.k]) or not cfg.polish_ok(sl[p.k]):
            clash("v_pol_away", t=at(p), a=p.startup)
        if (p.startup, p.k) in sk:
            clash("v_pol_meet", t=at(p), a=p.startup)
        if (p.startup, p.day) in psd:
            clash("v_pol_twice", a=p.startup, d=cfg.days[p.day]["label"])
        psd.add((p.startup, p.day))
        pcap[p.k] += 1
        if pcap[p.k] > max(1, cfg.pol_cap):
            clash("v_pol_full", t=at(p))
    for p in startups + hosts:
        c = count_s[p.name] if p.role == "startup" else count_h[p.name]
        if p.max_m and c > p.max_m:
            clash("v_max", a=p.name, n=c, m=p.max_m)
    if packing in ("front", "block"):
        for h in hosts:
            for d in range(len(cfg.days)):
                pat = "".join("1" if (h.name, s.k) in hk else "0"
                              for s in slots if s.day == d and h.available(s))
                core = pat.rstrip("0") if packing == "front" else pat.strip("0")
                if "0" in core:
                    issues.append(("gap", T("v_gap", a=h.name, d=cfg.days[d]["label"])))
    return issues


# --------------------------------------------------------------------------------------
# Derived views
# --------------------------------------------------------------------------------------
def now_for(cfg: EventConfig) -> datetime:
    try:
        return datetime.now(ZoneInfo(cfg.tz))
    except Exception:
        return datetime.now(ZoneInfo("UTC"))


def auto_status(day: int, start: int, end: int, cfg: EventConfig, now: datetime) -> str:
    dd = cfg.day_date(day)
    if dd is None:
        return "Scheduled"
    today, nm = now.date(), now.hour * 60 + now.minute
    if dd < today:
        return "Done"
    if dd > today:
        return "Scheduled"
    return "Scheduled" if nm < start else ("Ongoing" if nm < end else "Done")


def eff_status(m: Meeting, cfg: EventConfig, statuses: dict, now: datetime) -> str:
    s = statuses.get(m.mid)
    return s if s in STATUSES else auto_status(m.day, m.start, m.end, cfg, now)


def missed_meetings(parked, statuses: dict) -> list[dict]:
    """No-shows whose seat somebody else has by now: no longer on the board, but they were arranged and count as no-shows."""
    return [m for m in parked or [] if isinstance(m, dict) and statuses.get(f"{m.get('startup')}|{m.get('host')}") == "No-Show"]


def pol_status(p: Polish, cfg: EventConfig, statuses: dict, now: datetime) -> str:
    s = statuses.get(p.pid)
    return s if s in STATUSES else auto_status(p.day, p.start, p.end, cfg, now)


def day_rows(day: int, cfg: EventConfig, slots: list[Slot], startups: list[Party],
             hosts: list[Party], meetings: list[Meeting], compact: bool = False,
             polish: list[Polish] = ()) -> list[dict]:
    """Rows for one day's timeline.
    Row kinds: slot rows, 'lunch', 'divider' (start of a new session without a lunch before it)
    and 'done' (compact=True folds the empty tail into one row)."""
    by_k, pol_k = defaultdict(list), defaultdict(list)
    for m in meetings:
        by_k[m.k].append(m)
    for p in polish:
        pol_k[p.k].append(p)
    ds = [s for s in slots if s.day == day]
    rows, lunch_added = [], not cfg.has_lunch()
    lunch = {"lunch": True, "start": cfg.lunch_start, "end": cfg.lunch_end,
             "time": f"{fmt(cfg.lunch_start)}–{fmt(cfg.lunch_end)}" if cfg.has_lunch() else ""}
    sessions = cfg.session_list()
    prev_sess = None
    for sl in ds:
        if not lunch_added and sl.start >= cfg.lunch_end:
            rows.append(lunch)
            lunch_added = True
        si = cfg.session_of(sl.start)
        if prev_sess is not None and si != prev_sess and si >= 0 and not rows[-1].get("lunch"):
            rows.append({"lunch": False, "divider": True, "session": si, "time": "",
                         "label": sessions[si]["name"]})
        prev_sess = si
        tables = [None] * cfg.tables
        for m in by_k[sl.k]:
            if 1 <= m.table <= cfg.tables:
                tables[m.table - 1] = m
        busy_s = {m.startup for m in by_k[sl.k]} | {p.startup for p in pol_k[sl.k]}
        busy_h = {m.host for m in by_k[sl.k]}
        rows.append({
            "lunch": False, "slot": sl, "start": sl.start, "end": sl.end, "session": si,
            "time": f"{fmt(sl.start)}–{fmt(sl.end)}", "tables": tables,
            "polish": sorted(pol_k[sl.k], key=lambda p: p.startup),
            "waiting": [s.name for s in startups if s.available(sl) and s.name not in busy_s],
            "resting": [h.name for h in hosts if h.available(sl) and h.name not in busy_h],
        })
    if not lunch_added and ds and ds[-1].end <= cfg.lunch_start:
        rows.append(lunch)
    if compact:
        last = max((i for i, r in enumerate(rows) if r.get("tables") and (any(r["tables"]) or r["polish"])),
                   default=-1)
        if last < len(rows) - 1:
            at = rows[last]["end"] if last >= 0 else None
            rows = rows[:last + 1] + [{"lunch": False, "done": True, "at": at, "time": ""}]
    return rows


def attendance(cfg: EventConfig, p: Party) -> str:
    if p.absent:
        return "Not attending"
    if len(p.days) == len(cfg.days):
        return "All days"
    return ", ".join(cfg.day_short(d) for d in sorted(p.days)) + " only"


def startup_summary(cfg, startups, hosts, meetings, statuses, now, sep=" • ", polish=()) -> pd.DataFrame:
    hl = {h.name: host_label(h) for h in hosts}
    pol = defaultdict(list)
    for p in polish:
        pol[p.startup].append(p)
    by_s = defaultdict(list)
    for m in meetings:
        by_s[m.startup].append(m)
    recs = []
    for s in startups:
        ms = sorted(by_s[s.name], key=lambda m: (m.day, m.start))
        rec = {
            "Startup Name": s.name,
            "Presenter": s.presenter,
            "Attendance": attendance(cfg, s),
            "Domain": s.domain_text,
            "Priority": "★" if s.priority else "",
            "Total Meetings": len(ms),
            "No-Shows": sum(eff_status(m, cfg, statuses, now) == "No-Show" for m in ms),
            "Eligible Hosts": sum(compatible(s, h) for h in hosts),
            "Pitch Polishing": sep.join(f"{cfg.day_short(p.day)} {fmt(p.start)}" for p in pol[s.name]) or "-",
        }
        for d, dd in enumerate(cfg.days):
            rec[f"{dd['label']} Partners"] = sep.join(
                f"{fmt(m.start)}  {hl.get(m.host, m.host)}" for m in ms if m.day == d) or "-"
        recs.append(rec)
    return pd.DataFrame(recs)


def host_summary(cfg, hosts, meetings, statuses, now) -> pd.DataFrame:
    by_h = defaultdict(list)
    for m in meetings:
        by_h[m.host].append(m)
    recs = []
    for h in hosts:
        ms = sorted(by_h[h.name], key=lambda m: (m.day, m.start))
        rec = {"Host": h.name, "Contact": h.contact, "Type": h.kind, "Total Meetings": len(ms)}
        for d, dd in enumerate(cfg.days):
            dm = [m for m in ms if m.day == d]
            rec[f"{dd['label']}"] = (f"{len(dm)} meetings, {fmt(dm[0].start)} to {fmt(dm[-1].end)}"
                                    if dm else "-")
        rec["Startups Met"] = ", ".join(m.startup for m in ms if eff_status(m, cfg, statuses, now) != "No-Show") or "-"
        recs.append(rec)
    return pd.DataFrame(recs)


def meetings_table(cfg, meetings, statuses, now, hosts=()) -> pd.DataFrame:
    hc = {h.name: h.contact for h in hosts}
    return pd.DataFrame([{
        "Day": cfg.days[m.day]["label"], "Date": str(cfg.day_date(m.day) or ""),
        "Start": fmt(m.start), "End": fmt(m.end), "Table": m.table,
        "Startup": m.startup, "Host": m.host, "Contact": hc.get(m.host, ""),
        "Status": eff_status(m, cfg, statuses, now),
    } for m in meetings], columns=["Day", "Date", "Start", "End", "Table", "Startup", "Host", "Contact", "Status"])


# --------------------------------------------------------------------------------------
# Excel export
# --------------------------------------------------------------------------------------
XF = "Arial"
C_NAVY, C_COB, C_INK, C_MUT = "152C5B", "2B65D9", "191F28", "4E5968"
C_LINE, C_ZONE, C_FAINT, C_BAND = "E1E6EF", "EEF2FF", "B8C0CF", "F7F9FC"
ST_STYLE = {"Scheduled": ("EEF0F4", "4A5168"), "Ongoing": ("2B65D9", "FFFFFF"),
            "Done": ("DDF2E3", "1E7B34"), "No-Show": ("FDE2E6", "B4132D")}
CELL_TINT = {"Ongoing": "EAF0FF", "Done": "F4F5F7", "No-Show": "FFF0F2"}
NAME_COLORS = ["2B65D9", "C2255C", "0B7A75", "B45309", "6D28D9", "0E7490", "A21CAF",
               "3F6212", "9A3412", "1D4ED8", "BE123C", "047857", "7C3AED", "155E75"]


def _f(size=10, bold=False, color=C_INK, italic=False) -> Font:
    return Font(name=XF, size=size, bold=bold, color=color, italic=italic)


def _if(size=10, bold=False, color=C_INK) -> InlineFont:
    return InlineFont(rFont=XF, sz=size, b=bold, color=Color(rgb="FF" + color))


def _fill(c: str) -> PatternFill:
    return PatternFill("solid", start_color=c, end_color=c)


def _lines(text: str, chars: float) -> int:
    return sum(max(1, -(-len(p) // max(1, int(chars)))) for p in str(text).split("\n"))


def startup_colors(startups) -> dict:
    return {s.name: NAME_COLORS[i % len(NAME_COLORS)] for i, s in enumerate(startups)}


def _table_sheet(wb, title, heading, sub, df, widths, center=(), wrap=(), bar=None):
    w = wb.create_sheet(title)
    w.sheet_view.showGridLines = False
    w.column_dimensions["A"].width = 2
    w.row_dimensions[1].height = 10
    w.cell(2, 2, heading).font = _f(16, True, C_NAVY)
    w.row_dimensions[2].height = 26
    w.cell(3, 2, sub).font = _f(10, color=C_MUT)
    hr, line = 5, Side(style="thin", color=C_LINE)
    for j, col in enumerate(df.columns):
        c = w.cell(hr, 2 + j, col)
        c.fill, c.font = _fill(C_HEAD), _f(10, True, C_HEAD_TXT)
        c.alignment = Alignment(horizontal="center" if col in center else "left", vertical="center", indent=0 if col in center else 1)
        w.column_dimensions[get_column_letter(2 + j)].width = widths.get(col, 16)
    w.row_dimensions[hr].height = 26
    for i, rec in enumerate(df.itertuples(index=False)):
        r, maxl = hr + 1 + i, 1
        for j, (col, v) in enumerate(zip(df.columns, rec)):
            c = w.cell(r, 2 + j, v)
            c.font = _f(10, bold=(j == 0), color=("B8860B" if v == "★" else C_INK))
            c.alignment = Alignment(vertical="center", horizontal="center" if col in center else "left",
                                    wrap_text=col in wrap, indent=0 if col in center else 1)
            c.border = Border(bottom=line)
            if i % 2:
                c.fill = _fill(C_BAND)
            if col in wrap and isinstance(v, str):
                maxl = max(maxl, _lines(v, widths.get(col, 16) * 1.1))
        w.row_dimensions[r].height = max(24, 13.5 * maxl + 9)
    last = hr + len(df)
    if bar and bar in df.columns and len(df):
        L = get_column_letter(2 + list(df.columns).index(bar))
        w.conditional_formatting.add(f"{L}{hr + 1}:{L}{last}", DataBarRule(
            start_type="num", start_value=0, end_type="max", color="8FA6F5", showValue=True))
    w.freeze_panes = w.cell(hr + 1, 3)
    if len(df):
        w.auto_filter.ref = f"B{hr}:{get_column_letter(1 + len(df.columns))}{last}"
    return w, hr


# Pastel by default, one hue apart. Polishing uses grey, so pink and yellow are free here
HOST_PALETTE = ["CFE5FA", "CDEFD9", "E0D7F5", "FDDCC4", "C9ECEC", "E4EFC9", "D6DCF7", "F0E2D0",
                "D3E8E1", "E9D8EF", "FBEFC0", "DDEBD3", "F9D5DC", "F6E7C9", "C7E6F2", "E3DDF0"]
# Pitch polishing is neutral slate grey (1st light, 2nd deeper) so every pastel stays free for partners and startups
POLISH_FILL = {1: "E4E8EF", 2: "C9D0DC"}
POLISH_FILL_MORE = "F1F3F6"
C_HEAD, C_HEAD_TXT, C_GRID, C_BREAK = "EEF1F6", "334155", "D9DDE5", "F6F7F9"


def text_on(hex_fill: str) -> str:
    r, g, b = (int(hex_fill[i:i + 2], 16) / 255 for i in (0, 2, 4))
    return "FFFFFF" if 0.2126 * r + 0.7152 * g + 0.0722 * b < 0.5 else "1F2430"


def pastel_tones(n: int) -> list[str]:
    """n clearly different pastel colours: hues spread evenly round the colour wheel, and hues next to each
    other get a different lightness, so even 40 partners never share a colour."""
    import colorsys
    out = []
    step = max(1, round(n * 0.382))
    while math.gcd(step, n) != 1:
        step += 1
    for i in range(n):
        j = (i * step) % n
        lt, st_ = [(0.90, 0.75), (0.85, 0.66), (0.80, 0.56)][j % 3]
        r, g, b = colorsys.hls_to_rgb(j / n, lt, st_)
        out.append(f"{round(r * 255):02X}{round(g * 255):02X}{round(b * 255):02X}")
    return out


def host_colors(hosts) -> dict:
    """Each host (organisation) keeps one colour everywhere. Up to 16 hosts use the hand picked palette,
    bigger events get as many evenly spread pastel colours as there are hosts."""
    pal = HOST_PALETTE if len(hosts) <= len(HOST_PALETTE) else pastel_tones(len(hosts))
    return {h.name: pal[i % len(pal)] for i, h in enumerate(hosts)}


def polish_fill(n: int) -> str:
    return POLISH_FILL.get(n, POLISH_FILL_MORE)


def host_paren(h) -> str:
    """'(Raymond - Focus Tech)' like the team's sheet."""
    if isinstance(h, str):
        return f"({h})"
    return f"({h.contact} - {h.name})" if h.contact else f"({h.name})"


def day_banner(cfg: EventConfig, d: int) -> str:
    dd = cfg.day_date(d)
    if not dd:
        return f"{cfg.days[d]['label']} - Matching Schedule"
    return f"{dd:%a, %b} {dd.day}, {dd.year} - Matching Schedule"


def attendance_notes(cfg: EventConfig, startups) -> list[tuple[str, str]]:
    notes = []
    absent = [s.name for s in startups if s.absent]
    if absent:
        notes.append(("NOT HERE", ", ".join(absent)))
    if len(cfg.days) > 1:
        groups = defaultdict(list)
        for s in startups:
            if s.days and len(s.days) < len(cfg.days):
                groups[tuple(sorted(s.days))].append(s.name)
        for ds_, names in sorted(groups.items()):
            notes.append((f"ONLY {' & '.join(cfg.day_short(d).upper() for d in ds_)}", ", ".join(names)))
    return notes


PP_TITLE = "Pitching Practice Schedule"


def build_practice_sheet(wb, cfg, slots, startups, polish, statuses, now, notes, index=1):
    """Pitching practice tab, one row per polishing seat. Returns {(day, k): [startup cell refs]}
    so the main schedule can point at it with formulas."""
    days = [d for d in range(len(cfg.days)) if d in cfg.pol_days or any(p.day == d for p in polish)]
    if not days:
        return {}
    ws = wb.create_sheet(PP_TITLE, index)
    ws.sheet_view.showGridLines = False
    P = {x.name: x for x in startups}
    grid = Side(style="thin", color=C_GRID)
    box = Border(left=grid, right=grid, top=grid, bottom=grid)
    center = Alignment(horizontal="center", vertical="center", wrap_text=True)
    left = Alignment(horizontal="left", vertical="center", wrap_text=True, indent=1)
    for col, w in zip("ABCDEF", (2, 16, 26, 20, 14, 64)):
        ws.column_dimensions[col].width = w
    ws.row_dimensions[1].height = 10
    ws.cell(2, 2, f"{cfg.name} - Pitching Practice Schedule ({cfg.interval}-Min Rehearsals)").font = _f(16, True, C_NAVY)
    ws.row_dimensions[2].height = 28
    cap = max(1, cfg.pol_cap)
    by_k = defaultdict(list)
    for p in polish:
        by_k[p.k].append(p)
    refs, status_cells, r = {}, [], 4
    for d in days:
        ws.merge_cells(start_row=r, start_column=2, end_row=r, end_column=6)
        c = ws.cell(r, 2, day_banner(cfg, d).replace("Matching Schedule",
                                                     f"Pitching Practice Schedule ({cfg.days[d]['label']})"))
        c.font, c.alignment = _f(12, True, C_NAVY), Alignment(vertical="center", indent=1)
        for cc in range(2, 7):
            ws.cell(r, cc).fill = _fill("E8EDF7")
        ws.row_dimensions[r].height = 24
        r += 1
        for cc, txt in enumerate((f"Time Slot ({cfg.interval}m)", "Startup", "Presenter", "Status",
                                  "Focus / Mentor Note"), 2):
            c = ws.cell(r, cc, txt)
            c.fill, c.font, c.alignment, c.border = _fill(C_HEAD), _f(10, True, C_HEAD_TXT), center, box
        ws.row_dimensions[r].height = 24
        r += 1
        for row in day_rows(d, cfg, slots, startups, [], []):
            if row["lunch"]:
                vals = (row["time"].replace("–", " - "), "LUNCH BREAK", "-", "-", "Lunch Break")
                for cc, v in enumerate(vals, 2):
                    c = ws.cell(r, cc, v)
                    c.fill, c.border = _fill(C_BREAK), box
                    c.font = _f(10, False, "6B7280", italic=True)
                    c.alignment = left if cc in (3, 6) else center
                r += 1
                continue
            if row.get("tables") is None:
                continue
            k, first = row["slot"].k, r
            seats = sorted(by_k[k], key=lambda p: p.startup)
            for i in range(cap):
                p = seats[i] if i < len(seats) else None
                ws.cell(r, 2, f"{fmt(row['start'])} - {fmt(row['end'])}" if i == 0 else None)
                ws.cell(r, 3, p.startup if p else None).font = _f(10.5, True, C_INK)
                ws.cell(r, 4, (P[p.startup].presenter if p and p.startup in P else None) or None).font = _f(10)
                sc = ws.cell(r, 5, pol_status(p, cfg, statuses, now) if p else None)
                sc.font = _f(10)
                ws.cell(r, 6, notes.get(p.pid) if p else None).font = _f(10)
                for cc in range(2, 7):
                    ws.cell(r, cc).border = box
                    ws.cell(r, cc).alignment = left if cc in (3, 6) else center
                ws.cell(r, 2).font = _f(10.5, True)
                status_cells.append(sc.coordinate)
                refs.setdefault((d, k), []).append(f"C{r}")
                ws.row_dimensions[r].height = max(22, 13 * _lines(notes.get(p.pid, "") if p else "", 64 * 1.1) + 9)
                r += 1
            if cap > 1:
                ws.merge_cells(start_row=first, start_column=2, end_row=r - 1, end_column=2)
        r += 1
    dv = DataValidation(type="list", formula1='"' + ",".join(STATUSES) + '"', allow_blank=True)
    for coord in status_cells:
        dv.add(coord)
    ws.add_data_validation(dv)
    rng = f"E4:E{r}"
    for s_, (bg, fg) in {**ST_STYLE, "Scheduled": ("EBF1FD", "2B65D9")}.items():
        ws.conditional_formatting.add(rng, CellIsRule(operator="equal", formula=[f'"{s_}"'],
                                                      fill=_fill(bg), font=Font(color=fg, bold=True)))
    ws.freeze_panes = "C1"
    ws.page_setup.orientation = "landscape"
    ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    return refs


def build_excel(cfg, slots, startups, hosts, meetings, statuses, now, polish=(), pol_notes=None, missed=()) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Matching Schedule"
    ws.sheet_view.showGridLines = False
    wb.calculation.fullCalcOnLoad = True
    pp_refs = build_practice_sheet(wb, cfg, slots, startups, polish, statuses, now, pol_notes or {})
    pol_empty = []
    T = cfg.tables
    H = {h.name: h for h in hosts}
    hcol = host_colors(hosts)
    L = get_column_letter
    SE, TM = 2, 3
    MC, SC = (lambda i: 4 + 2 * i), (lambda i: 5 + 2 * i)
    PC, WC = 4 + 2 * T, 5 + 2 * T
    grid = Side(style="thin", color=C_GRID)
    box = Border(left=grid, right=grid, top=grid, bottom=grid)
    center = Alignment(horizontal="center", vertical="center", wrap_text=True)
    W_MEET, W_STAT, W_POL, W_WAIT = 27, 12, 22, 48

    ws.column_dimensions["A"].width = 2
    ws.column_dimensions[L(SE)].width = 15
    ws.column_dimensions[L(TM)].width = 15
    for i in range(T):
        ws.column_dimensions[L(MC(i))].width = W_MEET
        ws.column_dimensions[L(SC(i))].width = W_STAT
    ws.column_dimensions[L(PC)].width = W_POL
    ws.column_dimensions[L(WC)].width = W_WAIT

    ws.row_dimensions[1].height = 10
    ws.cell(2, SE, f"{cfg.name} ({cfg.interval}-Min Slots)").font = _f(18, True, C_NAVY)
    ws.row_dimensions[2].height = 30
    notes = attendance_notes(cfg, startups)
    r = 4
    if notes:
        # Hidden behind the row-group "+" button in the left margin (Excel and Google Sheets)
        c = ws.cell(3, SE, f"Attendance notes ({len(notes)}): click + on the left to show")
        c.font = _f(9, False, C_MUT, italic=True)
        for j, (head, names) in enumerate(notes):
            c = ws.cell(4 + j, SE)
            c.value = CellRichText(TextBlock(_if(10.5, True, "B4132D" if head == "NOT HERE" else C_NAVY), head + ": "),
                                   TextBlock(_if(10.5, False, C_INK), names))
            c.alignment = Alignment(vertical="center")
        ws.row_dimensions.group(4, 3 + len(notes), outline_level=1, hidden=True)
        ws.sheet_properties.outlinePr.summaryBelow = False
        r = 5 + len(notes)

    status_cells, meet_ranges, first = [], [], r
    for d in range(len(cfg.days)):
        ws.merge_cells(start_row=r, start_column=SE, end_row=r, end_column=WC)
        c = ws.cell(r, SE, day_banner(cfg, d))
        c.font, c.alignment = _f(12, True, C_NAVY), Alignment(vertical="center", indent=1)
        for cc in range(SE, WC + 1):
            ws.cell(r, cc).fill = _fill("E8EDF7")
        ws.row_dimensions[r].height = 24
        r += 1
        heads = ([(SE, cfg.nm("session")), (TM, f"{cfg.nm('time')} ({cfg.interval:g}m)")]
                 + [x for i in range(T) for x in ((MC(i), f"{cfg.nm('table')} {i + 1}"),
                                                  (SC(i), f"{cfg.nm('status')} {i + 1}"))]
                 + [(PC, cfg.nm("polish")), (WC, cfg.nm("waiting"))])
        for c_, txt in heads:
            c = ws.cell(r, c_, txt)
            c.fill, c.font, c.alignment, c.border = _fill(C_HEAD), _f(10, True, C_HEAD_TXT), center, box
        ws.row_dimensions[r].height = 26
        r += 1

        runs = []   # (session index, first row, last row)
        sessions = cfg.session_list()
        for row in day_rows(d, cfg, slots, startups, hosts, meetings, polish=polish):
            if row["lunch"] or row.get("divider"):
                label = "LUNCH BREAK" if row["lunch"] else str(row["label"]).upper()
                vals = {SE: "-", TM: row["time"].replace("–", " - ")}
                for i in range(T):
                    vals[MC(i)], vals[SC(i)] = label, "-"
                vals[PC], vals[WC] = label, label
                for cc in range(SE, WC + 1):
                    c = ws.cell(r, cc, vals.get(cc, ""))
                    c.fill, c.border, c.alignment = _fill(C_BREAK), box, center
                    c.font = _f(10, cc != SE and vals.get(cc) not in ("-", ""), "6B7280")
                ws.cell(r, TM).font = _f(10, True, C_INK)
                ws.row_dimensions[r].height = 24
                r += 1
                continue
            if runs and runs[-1][0] == row["session"] and runs[-1][2] == r - 1:
                runs[-1][2] = r
            else:
                runs.append([row["session"], r, r])
            c = ws.cell(r, TM, f"{fmt(row['start'])} - {fmt(row['end'])}")
            c.font, c.alignment, c.border = _f(10.5, True), center, box
            need = 2
            for i, m in enumerate(row["tables"]):
                mc, sc = ws.cell(r, MC(i)), ws.cell(r, SC(i))
                if m:
                    h = H.get(m.host, m.host)
                    fill = hcol.get(m.host, "FFFFFF")
                    mc.value = f"{m.startup}\n{host_paren(h)}"
                    mc.fill, mc.font = _fill(fill), _f(10, False, text_on(fill))
                    sc.value = eff_status(m, cfg, statuses, now)
                    sc.font = _f(10, False, "374151")
                    status_cells.append(sc.coordinate)
                    need = max(need, _lines(m.startup, W_MEET * 1.1) + _lines(host_paren(h), W_MEET * 1.15))
                else:
                    mc.value, sc.value = "-", "-"
                    mc.font = sc.font = _f(10, color="9CA3AF")
                mc.alignment, sc.alignment = center, center
                mc.border = sc.border = box
            pc = ws.cell(r, PC)
            ref = pp_refs.get((d, row["slot"].k))
            if ref:
                # linked to the Pitching Practice sheet: edit the startup there and this cell follows
                q = f"'{PP_TITLE}'!"
                pc.value = (f'=IF({q}{ref[0]}="","",{q}{ref[0]})' if len(ref) == 1
                            else f"=_xlfn.TEXTJOIN(CHAR(10),TRUE,{q}{ref[0]}:{ref[-1]})")
                if not row["polish"]:
                    pol_empty.append(pc.coordinate)
            elif row["polish"]:
                pc.value = "\n".join(p.startup for p in row["polish"])
            pc.font = _f(10.5, True, C_INK)
            if row["polish"]:
                pc.fill = _fill(polish_fill(max(p.n for p in row["polish"])))
                need = max(need, len(row["polish"]))
            pc.alignment, pc.border = center, box
            wc = ws.cell(r, WC, " • ".join(row["waiting"]) if row["waiting"] else "None (All in Sessions)")
            wc.font = _f(9.5, False, "374151", italic=not row["waiting"])
            wc.alignment, wc.border = Alignment(horizontal="center", vertical="center", wrap_text=True), box
            need = max(need, _lines(wc.value, W_WAIT * 1.25))
            ws.row_dimensions[r].height = max(34, 13 * need + 8)
            r += 1
        for si, a, b in runs:
            if b > a:
                ws.merge_cells(start_row=a, start_column=SE, end_row=b, end_column=SE)
            sname = sessions[si] if 0 <= si < len(sessions) else None
            c = ws.cell(a, SE, f"{sname['name']}\n({fmt(sname['start'])} - {fmt(sname['end'])})" if sname else "-")
            c.font, c.alignment = _f(10.5, True), center
            for rr in range(a, b + 1):
                ws.cell(rr, SE).border = box
        for i in range(T):
            meet_ranges.append((L(MC(i)), L(SC(i))))
        r += 1
    last = r

    dv = DataValidation(type="list", formula1='"' + ",".join(STATUSES) + '"', allow_blank=True,
                        showErrorMessage=True, errorTitle="Status", error="Pick a status from the list")
    for coord in status_cells:
        dv.add(coord)
    ws.add_data_validation(dv)
    srng = " ".join(f"{L(SC(i))}{first}:{L(SC(i))}{last}" for i in range(T))
    for s_ in ("Ongoing", "Done", "No-Show"):
        bg, fg = ST_STYLE[s_]
        ws.conditional_formatting.add(srng, CellIsRule(operator="equal", formula=[f'"{s_}"'],
                                                       fill=_fill(bg), font=Font(color=fg, bold=True)))
    for coord in pol_empty:
        ws.conditional_formatting.add(coord, FormulaRule(formula=[f"LEN({coord})>0"],
                                                         fill=_fill(POLISH_FILL[1])))
    for i in range(T):
        rng = f"{L(MC(i))}{first}:{L(MC(i))}{last}"
        ws.conditional_formatting.add(rng, FormulaRule(
            formula=[f'${L(SC(i))}{first}="No-Show"'], fill=_fill("EDEEF1"),
            font=Font(color="9CA3AF", strike=True)))
    ws.freeze_panes = ws.cell(1, MC(0))
    ws.page_setup.orientation = "landscape"
    ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True

    every = sorted([*meetings, *missed], key=lambda m: (m.day, m.start, m.table))   # the lists count a no-show also when its seat was given away
    sdf = startup_summary(cfg, startups, hosts, every, statuses, now, sep="\n", polish=polish)
    _table_sheet(wb, "Startup Summary", "Startup summary",
                 f"{len(every)} meetings across {sum(not s.absent for s in startups)} attending startups", sdf,
                 {"Startup Name": 24, "Presenter": 16, "Attendance": 16, "Domain": 18, "Priority": 9, "Total Meetings": 15,
                  "No-Shows": 11, "Eligible Hosts": 14, "Pitch Polishing": 18,
                  **{c_: 40 for c_ in sdf.columns if c_.endswith("Partners")}},
                 center=("Priority", "Total Meetings", "No-Shows", "Eligible Hosts"),
                 wrap=tuple(c_ for c_ in sdf.columns if c_.endswith("Partners")) + ("Pitch Polishing",),
                 bar="Total Meetings")
    hdf = host_summary(cfg, hosts, every, statuses, now)
    w, hr = _table_sheet(wb, "Host Summary", "Host summary", f"{len(hosts)} hosts", hdf,
                         {"Host": 26, "Contact": 18, "Type": 12, "Total Meetings": 15, "Startups Met": 60,
                          **{d_["label"]: 26 for d_ in cfg.days}},
                         center=("Type", "Total Meetings"), wrap=("Startups Met",), bar="Total Meetings")
    for i, h in enumerate(hosts):
        c = w.cell(hr + 1 + i, 2)
        c.fill, c.font = _fill(hcol[h.name]), _f(10, True, text_on(hcol[h.name]))
    mdf = meetings_table(cfg, every, statuses, now, hosts)
    w, hr = _table_sheet(wb, "All Meetings", "All meetings", "One row per meeting. Status can be changed here too",
                         mdf, {"Day": 9, "Date": 12, "Start": 9, "End": 9, "Table": 8, "Startup": 24,
                               "Host": 26, "Contact": 18, "Status": 13},
                         center=("Day", "Date", "Start", "End", "Table", "Status"))
    if len(mdf):
        Ls = get_column_letter(2 + list(mdf.columns).index("Status"))
        rng = f"{Ls}{hr + 1}:{Ls}{hr + len(mdf)}"
        dv2 = DataValidation(type="list", formula1='"' + ",".join(STATUSES) + '"', allow_blank=True)
        dv2.add(rng)
        w.add_data_validation(dv2)
        for s_, (bg, fg) in ST_STYLE.items():
            w.conditional_formatting.add(rng, CellIsRule(operator="equal", formula=[f'"{s_}"'],
                                                         fill=_fill(bg), font=Font(color=fg, bold=True)))
    bio = io.BytesIO()
    wb.save(bio)
    return bio.getvalue()



# --------------------------------------------------------------------------------------
# Sample data and file import
# --------------------------------------------------------------------------------------
def sample_frames() -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    d0 = date.today() + timedelta(days=7)
    days = pd.DataFrame({"Label": ["Day 1", "Day 2"], "Date": [d0, d0 + timedelta(days=1)]})
    s = [
        ("Voltra Energy", "Climate, B2B", "", "", "", "", True),
        ("MediKey", "HealthTech, AI, B2B", "", "", "", "", False),
        ("Kanto Robotics", "Hardware, AI", "", "", "", "", False),
        ("Seedline Agritech", "AgriTech", "", "", "", "", False),
        ("Parcelo", "Logistics, B2B", "", "", "", "", False),
        ("FinchPay", "Fintech, B2C", "", "", "", "", True),
        ("Lumen Health", "HealthTech, B2C", "", "", "", "", False),
        ("Tidewave Marine", "Climate", "", "", "", "", False),
        ("Glowlab Cosmetics", "K-Beauty, B2C", "", "", "", "", False),
        ("Aster Skin", "K-Beauty, B2C", "Day 2", "", "", "", False),
        ("Railmind", "Mobility, AI", "", "", "16:00", "", False),
        ("Quanta Ledger", "Fintech, AI, B2B", "", "", "", "", False),
        ("Brightcart", "SaaS, B2C", "", "", "", "", False),
        ("Nimbus Grid", "Climate, Hardware", "", "", "", "", False),
        ("Coral AI", "SaaS, AI/ML, B2B", "", "", "", "", True),
        ("Haneul Foods", "FoodTech, B2C", "", "", "", "Day 1 13:00-14:00", False),
        ("Pathwise", "EdTech", "Not here", "", "", "", False),
        ("Ondo Mobility", "Mobility", "Day 1", "", "", "", False),
        ("Silo Sense", "AgriTech, Hardware", "", "11:00", "", "", False),
        ("Kite Insure", "Fintech, B2C", "", "", "", "", False),
    ]
    startups = pd.DataFrame(s, columns=["Name", "Domain", "Days", "Available From", "Available Until",
                                        "Blocked Times", "Priority"])
    startups["Presenter"] = ["Aiden", "Hana", "Kenji", "Ravi", "Mia", "Leon", "Sora", "Noah", "Yuna", "Clara",
                             "Arun", "Jiwoo", "Ethan", "Min & Ivy", "Zoe", "Daniel", "Lily", "Ken", "Mateo", "Ava"]
    startups["Pitch Polishing"] = True
    startups["Max Meetings"] = None
    h = [
        ("Sunrise Ventures", "Grace Lim", "Investor", "", "", "", "", "", "B2C", "K-Beauty", None),
        ("Meridian Capital", "Daniel Ong", "Investor", "Day 2", "15:00", "17:00", "", "AI, Fintech", "", "", None),
        ("Halcyon Logistics", "Priya Nair", "Corporate", "", "", "", "", "", "Logistics, B2B", "K-Beauty, EdTech", None),
        ("Orchid Bank", "Marcus Tan", "Corporate", "Day 1", "", "", "", "", "Fintech", "K-Beauty, Hardware", None),
        ("Harbor Innovation Agency", "Mei Ling", "Agency", "", "", "", "Day 2 10:00-11:00", "", "", "", None),
        ("Lumen Corporate Ventures", "Jason Koh", "Investor", "", "", "", "", "", "AI", "", 16),
    ]
    hosts = pd.DataFrame(h, columns=HOST_COLS)
    return days, clean_frame(startups, "startup"), clean_frame(hosts, "host")


def blank_frames():
    days = pd.DataFrame({"Label": ["Day 1"], "Date": [date.today() + timedelta(days=7)]})
    return (days, clean_frame(pd.DataFrame(columns=STARTUP_COLS), "startup"),
            clean_frame(pd.DataFrame(columns=HOST_COLS), "host"))


ALIASES = {
    "name": "Name", "startup": "Name", "startup name": "Name", "company": "Name", "host": "Name",
    "host name": "Name", "investor": "Name", "partner": "Name",
    "domain": "Domain", "domains": "Domain", "sector": "Domain", "industry": "Domain",
    "days": "Days", "day": "Days", "attending days": "Days", "available days": "Days",
    "available from": "Available From", "from": "Available From", "start": "Available From",
    "available until": "Available Until", "until": "Available Until", "to": "Available Until",
    "cutoff": "Available Until", "end": "Available Until",
    "blocked times": "Blocked Times", "blocked": "Blocked Times", "unavailable": "Blocked Times",
    "restricted times": "Blocked Times",
    "priority": "Priority", "max meetings": "Max Meetings", "max": "Max Meetings",
    "type": "Type", "host type": "Type",
    "presenter": "Presenter", "speaker": "Presenter", "founder": "Presenter", "pitcher": "Presenter",
    "contact": "Contact", "contact person": "Contact", "person": "Contact", "representative": "Contact",
    "attendee": "Contact",
    "excluded domains": "Excluded Domains", "excludes": "Excluded Domains", "exclude": "Excluded Domains",
    "only domains": "Only Domains", "only meets": "Only Domains", "only": "Only Domains", "must be": "Only Domains",
    "preferred domains": "Preferred Domains", "prefers": "Preferred Domains", "preferred": "Preferred Domains",
    "interests": "Preferred Domains", "interest": "Preferred Domains", "focus areas": "Preferred Domains",
    "희망 분야": "Preferred Domains", "선호 분야": "Preferred Domains", "관심 분야": "Preferred Domains",
    "전용 분야": "Only Domains", "만나는 분야": "Only Domains", "필수 분야": "Only Domains",
    "스타트업": "Name", "스타트업명": "Name", "회사": "Name", "회사명": "Name", "기업": "Name", "기업명": "Name",
    "이름": "Name", "소속": "Name", "투자사": "Name", "발표자": "Presenter", "분야": "Domain", "섹터": "Domain",
    "산업": "Domain", "참석일": "Days", "참석": "Days", "일자": "Days", "날짜": "Days", "담당자": "Contact",
    "담당자명": "Contact", "참석자": "Contact", "참석자명": "Contact", "발표자명": "Presenter",
    "유형": "Type", "구분": "Type", "제외 분야": "Excluded Domains", "제외": "Excluded Domains",
    "우선": "Priority", "우선순위": "Priority", "불가 시간": "Blocked Times", "가능 시작": "Available From",
    "가능 종료": "Available Until", "최대 미팅": "Max Meetings", "피치 폴리싱": "Pitch Polishing",
}


def host_type(v) -> str:
    if is_blank(v):
        return "Investor"
    t = norm(v)
    for k in HOST_TYPES:
        if t == k.lower():
            return k
    if t in ("vc", "cvc", "fund", "angel", "investors", "family office", "pe"):
        return "Investor"
    if t in ("corporate partner", "corporates", "company", "enterprise", "corp"):
        return "Corporate"
    if t in ("government", "gov", "agency partner", "public"):
        return "Agency"
    return "Other"


def clean_frame(df: pd.DataFrame, role: str) -> pd.DataFrame:
    cols = STARTUP_COLS if role == "startup" else HOST_COLS
    df = df.rename(columns={c: ALIASES.get(norm(c), c) for c in df.columns})
    df = df.loc[:, ~df.columns.duplicated()]
    out = pd.DataFrame(index=range(len(df)))
    for c in cols:
        src = df[c] if c in df.columns else pd.Series([None] * len(df))
        src = src.reset_index(drop=True)
        if c == "Priority":
            out[c] = src.map(to_bool).astype(bool)
        elif c == "Max Meetings":
            out[c] = pd.to_numeric(src, errors="coerce").astype("float64")
        elif c in ("Available From", "Available Until"):
            out[c] = src.map(lambda v: "" if is_blank(v) else tstr(v)).astype(object)
        elif c == "Type":
            out[c] = src.map(host_type).astype(object)
        elif c == "Days":
            out[c] = src.map(lambda v: "Not here" if isinstance(v, str) and norm(v) in ABSENT_WORDS
                             else ("" if is_blank(v) else str(v).strip())).astype(object)
        elif c == "Pitch Polishing":
            out[c] = src.map(lambda v: True if is_blank(v) else to_bool(v)).astype(bool)
        else:
            out[c] = src.map(lambda v: "" if is_blank(v) else str(v).strip()).astype(object)
    return out


def read_upload(file) -> pd.DataFrame:
    name = file.name.lower()
    if name.endswith((".xlsx", ".xls")):
        return pd.read_excel(file, dtype=object, keep_default_na=False, na_values=["", "#N/A", "nan", "NaN"])
    raw = file.getvalue()
    for enc in ("utf-8-sig", "cp949", "latin-1"):
        try:
            return pd.read_csv(io.BytesIO(raw), dtype=object, encoding=enc, sep=None, engine="python",
                               keep_default_na=False, na_values=["", "#N/A", "nan", "NaN"])
        except (UnicodeDecodeError, pd.errors.ParserError):
            continue
    raise ValueError("Could not read the file. Save it as UTF-8 CSV or .xlsx")


# ---- workbooks with several tabs ----
SHEET_HINTS = {
    "startup": ("startup", "스타트업", "참가", "참여", "portfolio", "포트폴리오", "company list", "기업 목록", "기업목록"),
    "partner": ("partner", "파트너", "investor", "투자", "vc", "corporate", "corp", "buyer", "바이어", "기관", "host",
                "호스트", "lp"),
}


def _known_header(c: str) -> bool:
    n = norm(c)
    if not n:
        return False
    if n in ALIASES:
        return True
    return any(w in n for k in DIR_ALIASES for _, words in DIR_ALIASES[k] for w in words if len(w) > 2)


def sub_header(hdr: list, row) -> list | None:
    """The row under the header, when it is a second header row under merged cells (short labels, at least one
    under an empty header cell). Returns the joined names, or None when it is just the first data row."""
    cells = [str(v).strip() for v in row]
    filled = [j for j, c in enumerate(cells) if c]
    if len(filled) < 2 or len(filled) > max(2, len(cells) // 2):
        return None
    if not any(not hdr[j] for j in filled):
        return None
    if any(len(cells[j]) > 15 or "@" in cells[j] or re.search(r"\d{3}", cells[j]) for j in filled):
        return None
    out, parent = [], ""
    for j, h in enumerate(hdr):
        parent = h or parent
        out.append(f"{parent} {cells[j]}".strip() if cells[j] else h)
    return out


def detect_header(raw: pd.DataFrame) -> pd.DataFrame:
    """Sheets often start with a title or notes. Use the row that looks most like column names as the header."""
    raw = raw.map(lambda v: "" if is_blank(v) else v)
    best_i, best = 0, -1.0
    for i in range(min(15, len(raw))):
        cells = [str(v).strip() for v in raw.iloc[i] if str(v).strip()]
        if len(cells) < 2:
            continue
        texty = sum(1 for c in cells if not re.fullmatch(r"[\d.,:/\- ]+", c))
        score = texty + 3 * sum(_known_header(c) for c in cells)
        if score > best:
            best, best_i = score, i
    hdr, seen, cols = [str(v).strip() for v in raw.iloc[best_i]], {}, []
    start = best_i + 1
    sub = sub_header(hdr, raw.iloc[start]) if start < len(raw) else None
    if sub:   # a two-row header (기업명 over 국문 | 영문): join them, '기업명 국문', '기업명 영문'
        hdr, start = sub, start + 1
    for j, h in enumerate(hdr):
        h = h or f"Column {j + 1}"
        seen[h] = seen.get(h, 0) + 1
        cols.append(h if seen[h] == 1 else f"{h} ({seen[h]})")
    df = raw.iloc[start:].copy()
    df.columns = cols
    df = df.loc[:, [not c.startswith("Column ") or any(str(v).strip() for v in df[c]) for c in df.columns]]
    df = df[[any(str(v).strip() for v in r) for r in df.itertuples(index=False)]].reset_index(drop=True)
    return df


def read_book(file) -> dict:
    """Every tab of a workbook (or the one table in a CSV) as {name: DataFrame}, empty tabs left out."""
    name = file.name.lower()
    if name.endswith((".xlsx", ".xls")):
        sheets = pd.read_excel(file, sheet_name=None, header=None, dtype=object, keep_default_na=False,
                               na_values=["", "#N/A", "nan", "NaN"])
        out = {}
        for sn, raw in sheets.items():
            raw = raw.map(lambda v: int(v) if isinstance(v, float) and v.is_integer() else v)   # 2025.0 -> 2025
            if raw.dropna(how="all").empty:
                continue
            df = detect_header(raw)
            if len(df.columns) >= 2 and len(df):      # skip cover / notes tabs
                out[str(sn)] = df
        if not out:
            raise ValueError("The workbook has no rows")
        return out
    return {"CSV": read_upload(file)}


def sheet_score(name: str, df: pd.DataFrame, target: str) -> float:
    kind = "partner" if target in ("host", "partner") else "startup"
    other = "startup" if kind == "partner" else "partner"
    n = norm(name)
    sc = 6.0 if any(w in n for w in SHEET_HINTS[kind]) else 0.0
    sc -= 4.0 if any(w in n for w in SHEET_HINTS[other]) else 0.0
    taken = set()
    for c in df.columns:
        f = guess_dir(c, kind, taken)
        if f not in ("(new)", "(ignore)"):
            taken.add(f)
    return sc + len(taken) + min(len(df), 500) / 1000


def book_text(book: dict, names: list) -> str:
    names = [n for n in names if n in book]
    if not names:
        return ""
    if len(names) == 1:
        return book[names[0]].to_csv(sep="\t", index=False)
    parts = []
    for n in names:
        d = book[n].copy()
        d.insert(0, "Sheet", n)
        parts.append(d)
    return pd.concat(parts, ignore_index=True).fillna("").to_csv(sep="\t", index=False)


def load_book(tag: str, book: dict, target: str, paste_key: str) -> str:
    """Remember the workbook, pick the tab that fits best and put it in the paste box. Returns the tab name."""
    ss()[f"book_{tag}"] = book
    best = max(book, key=lambda n: sheet_score(n, book[n], target))
    ss()[f"sheets_{tag}"] = [best]
    ss()[paste_key] = book_text(book, [best])
    return best


def cb_sheets(tag: str, paste_key: str):
    ss()[paste_key] = book_text(ss().get(f"book_{tag}", {}), ss().get(f"sheets_{tag}") or [])


def sheet_picker(tag: str, paste_key: str):
    """When a workbook has several tabs: choose one or more (same columns are combined)."""
    book = ss().get(f"book_{tag}")
    if not book or len(book) < 2:
        return
    st.multiselect(T("sheets_pick", n=len(book)), list(book), key=f"sheets_{tag}", on_change=cb_sheets,
                   args=(tag, paste_key), format_func=lambda n: T("sheet_rows", s=n, n=len(book[n])),
                   help=T("sheets_help"), placeholder=T("pick"))


SPLIT_HOST = "Contact - Organisation (split)"
FREE = "Availability"            # words such as "오후만": hours.py puts them into the four columns below
FREE_COLS = ("Days", "Available From", "Available Until", "Blocked Times")
FREE_HEAD = re.compile(r"가능(한)?(시간|일시|일정|날짜|일$)|참[석가여](시간|일시|일정)|(?<!un)availab")
GUESS = [  # (words in the header, field)
    (("present", "speaker", "pitcher", "founder"), "Presenter"),
    (("contact", "attendee", "representative", "person"), "Contact"),
    (("exclud", "avoid", "not interested"), "Excluded Domains"),
    (("only", "must", "required"), "Only Domains"),
    (("prefer", "interest", "focus area", "thesis", "wish"), "Preferred Domains"),
    (("type", "kind", "category"), "Type"),            # hosts only (startups have no Type)
    (("domain", "sector", "industry", "category", "vertical"), "Domain"),
    (("block", "unavail", "busy", "restricted"), "Blocked Times"),
    (("polish", "practice", "rehears"), "Pitch Polishing"),
    (("priority", "vip", "focus startup"), "Priority"),
    (("max",), "Max Meetings"),
    (("from", "arriv", "start time"), "Available From"),
    (("until", "leave", "cutoff", "cut-off", "end time"), "Available Until"),
    (("day", "date", "attend"), "Days"),
    (("startup", "company", "name", "organisation", "organization", "investor", "partner", "host", "firm"), "Name"),
]


def parse_paste(raw: str):
    """Cells copied from Google Sheets / Excel (tab separated, first row = headers) -> DataFrame."""
    raw = (raw or "").strip("\n")
    if not raw.strip():
        return None
    sep = "\t" if "\t" in raw.splitlines()[0] else ","
    try:
        df = pd.read_csv(io.StringIO(raw), sep=sep, dtype=object, keep_default_na=False, engine="python")
    except Exception:  # noqa: BLE001
        return None
    df.columns = [str(c).strip() or f"Column {i + 1}" for i, c in enumerate(df.columns)]
    df = df.loc[:, [any(not is_blank(v) for v in df[c]) or not c.startswith("Unnamed") for c in df.columns]]
    df = df[[any(not is_blank(v) for v in r) for r in df.itertuples(index=False)]].reset_index(drop=True)
    return df if len(df.columns) else None


def guess_field(header: str, role: str, taken: set) -> str:
    cols = STARTUP_COLS if role == "startup" else HOST_COLS
    n = norm(header)
    own = next((c for c in cols if n in {norm(col_label(role, c)), norm(default_label(role, c, "en")),
                                         norm(default_label(role, c, "ko"))}), None)
    if own and own not in taken:
        return own
    tight = n.replace(" ", "")
    cand = next((f for a, f in ALIASES.items() if a.replace(" ", "") == tight and f in cols), None) \
        or next((c for c in cols if c.lower() == n), None)
    if not cand:
        for words, f in GUESS:
            if f in cols and any(w in n for w in words):
                cand = f
                break
        else:
            cand = FREE if FREE_HEAD.search(tight) else None
    return cand if cand and cand not in taken else "(ignore)"


def free_cells(v, cfg: EventConfig) -> dict | None:
    """The cells of the participant table for words such as "둘째 날 불참". None: a person has to read them."""
    if is_blank(v):
        return {}
    noon = (cfg.lunch_start, cfg.lunch_end) if cfg.has_lunch() else (720, 720)
    r = hours.read(v, [cfg.day_date(d) for d in range(len(cfg.days))], cfg.start, cfg.end, noon)
    if r is None:
        return None

    def day(d: int) -> str:     # by its number when the name of the day would be taken apart
        return str(d + 1) if re.search(r"[;,/|&+]", cfg.labels[d]) else cfg.labels[d]
    when = [f"{'' if d is None else day(d) + ' '}{fmt(a)}-{fmt(b)}" for d, a, b in r["blocked"]]
    return {"Days": "Not here" if not r["days"] else "" if len(r["days"]) == len(cfg.days) else "; ".join(map(day, r["days"])),
            "Available From": fmt(r["from"]) if r["from"] else "", "Available Until": fmt(r["until"]) if r["until"] else "",
            "Blocked Times": "; ".join(when)}


def default_label(role: str, col: str, lg: str | None = None) -> str:
    L = COL_LABELS[lg or lang()]
    return L.get("_host_name", "Organisation") if role == "host" and col == "Name" else L.get(col, col)


def col_label(role: str, col: str) -> str:
    """Heading shown in the participant tables. Renaming only changes the display, never the data."""
    return (st.session_state.get(f"lbl_{role}_{col}") or "").strip() or default_label(role, col)


def labelled(role: str, config: dict) -> dict:
    for col, cc in config.items():
        cc["label"] = col_label(role, col)
    return config


def map_key(role: str, i: int, header: str) -> str:
    return f"map_{role}_{i}_{hashlib.md5(header.encode()).hexdigest()[:6]}"


# --------------------------------------------------------------------------------------
# Streamlit state helpers
# --------------------------------------------------------------------------------------
def ss():
    return st.session_state


def set_frames(days, startups, hosts, cfg: dict | None = None):
    s = ss()
    s.days_base, s.s_base, s.h_base = days, startups, hosts
    s.days_df, s.s_df, s.h_df = days, startups, hosts
    s.ver = s.get("ver", 0) + 1
    c = cfg or {}
    s.ev_name = c.get("name", s.get("ev_name", "Smart Cities Selection Days"))
    s.t_start = time.fromisoformat(c.get("start", "10:00"))
    s.t_end = time.fromisoformat(c.get("end", "17:00"))
    s.interval = int(c.get("interval", 20))
    buf = float(c.get("buffer", 0) or 0)
    s.buffer_m, s.buffer_s = int(buf), int(round((buf - int(buf)) * 60))
    labels_ = c.get("col_labels", {}) or {}
    for role_, cols_ in (("startup", STARTUP_COLS), ("host", HOST_COLS)):
        for c_ in cols_:
            s[f"lbl_{role_}_{c_}"] = (labels_.get(role_, {}) or {}).get(c_) or ""
    names = c.get("names", {}) or {}
    for k_ in DEFAULT_NAMES:
        s[f"nm_{k_}"] = names.get(k_) or DEFAULT_NAMES[k_]
    s.lunch_on = bool(c.get("lunch_on", True))
    s.t_lunch_s = time.fromisoformat(c.get("lunch_start", "12:00"))
    s.t_lunch_e = time.fromisoformat(c.get("lunch_end", "13:00"))
    s.tables = int(c.get("tables", 6))
    s.tz = c.get("tz", "Asia/Singapore")
    s.sessions_txt = c.get("sessions", "Session A 10:00-12:00; Session B 13:00-15:00; Session C 15:00-17:00")
    s.pol_on = bool(c.get("pol_on", True))
    s.pol_days = list(c.get("pol_days", list(days["Label"]) if len(days) else []))
    s.t_pol_s = time.fromisoformat(c.get("pol_start", "10:00"))
    s.t_pol_e = time.fromisoformat(c.get("pol_end", "17:00"))
    s.pol_cap = int(c.get("pol_cap", 1))


def clear_marks() -> None:
    """Statuses, who was missing ("s", "h" or "b" for both) and practice notes, each by meeting."""
    ss().statuses, ss().absent, ss().pol_notes = {}, {}, {}


def init_state():
    s = ss()
    s.setdefault("absent", {})   # a session that was open before these were kept
    if "init" in s:
        return
    s.init = True
    s.result = None
    clear_marks()
    s.auto_refresh = True
    set_frames(*sample_frames())


def current_cfg() -> EventConfig:
    s = ss()
    days = []
    for _, r in s.days_df.reset_index(drop=True).iterrows():
        lab = "" if is_blank(r.get("Label")) else str(r.get("Label")).strip()
        if not lab:
            lab = f"Day {len(days) + 1}"
        dv = r.get("Date")
        days.append({"label": lab, "date": "" if is_blank(dv) else str(pd.Timestamp(dv).date())})
    if not days:
        days = [{"label": "Day 1", "date": ""}]
    tm = lambda t: t.hour * 60 + t.minute
    try:
        sessions, s.sess_err = parse_sessions(s.get("sessions_txt", "")), None
    except ValueError as e:
        sessions, s.sess_err = [], str(e)
    labels = [d["label"] for d in days]
    pol_days = [labels.index(x) for x in s.get("pol_days", []) if x in labels] if s.get("pol_on") else []
    return EventConfig(
        name=s.ev_name or "Business Matching", days=days, start=tm(s.t_start), end=tm(s.t_end),
        interval=int(s.interval), buffer=int(s.buffer_m) + int(s.buffer_s) / 60,
        lunch_start=tm(s.t_lunch_s) if s.lunch_on else None,
        lunch_end=tm(s.t_lunch_e) if s.lunch_on else None,
        tables=int(s.tables), tz=s.tz, sessions=sessions, pol_days=pol_days,
        pol_start=tm(s.t_pol_s), pol_end=tm(s.t_pol_e), pol_cap=int(s.pol_cap),
        names={k_: (s.get(f"nm_{k_}") or "").strip() for k_ in DEFAULT_NAMES
               if (s.get(f"nm_{k_}") or "").strip() and s.get(f"nm_{k_}").strip() != DEFAULT_NAMES[k_]})


def frames_hash(cfg: EventConfig, sdf: pd.DataFrame, hdf: pd.DataFrame) -> str:
    blob = json.dumps([asdict(cfg), sdf.to_dict("records"), hdf.to_dict("records")], default=str)
    return hashlib.sha1(blob.encode()).hexdigest()


def project_json(live: bool = True) -> str:
    d = project_dict(live)
    if "dir_df" in ss():
        d["directory"] = {k: json.loads(dir_doc(k)) for k in DIR_FIELDS}
    if ss().get("local_docs"):
        d["program_docs"] = ss().local_docs
    return json.dumps(d, default=str, indent=1)


def kept_result(r: dict | None) -> dict | None:
    """The part of the schedule that is saved."""
    return r and {k: v for k, v in r.items() if k in ("meetings", "polish", "parked", "packing", "status", "hash", "cfg", "born")}


def project_dict(live: bool = True) -> dict:
    """Everything needed to restore the event. live=False leaves out statuses and notes, which the team
    workspace stores per item."""
    s = ss()
    cfg = current_cfg()
    d = {
        "app": APP_TITLE, "version": 1,
        "config": {"name": cfg.name, "start": fmt(cfg.start), "end": fmt(cfg.end),
                   "interval": cfg.interval, "buffer": cfg.buffer, "lunch_on": bool(s.lunch_on),
                   "lunch_start": s.t_lunch_s.strftime("%H:%M"), "lunch_end": s.t_lunch_e.strftime("%H:%M"),
                   "tables": cfg.tables, "tz": cfg.tz, "sessions": s.sessions_txt,
                   "pol_on": bool(s.pol_on), "pol_days": list(s.pol_days),
                   "pol_start": s.t_pol_s.strftime("%H:%M"), "pol_end": s.t_pol_e.strftime("%H:%M"),
                   "pol_cap": int(s.pol_cap), "names": cfg.names,
                   "col_labels": {role_: {c_: s.get(f"lbl_{role_}_{c_}").strip() for c_ in cols_
                                          if (s.get(f"lbl_{role_}_{c_}") or "").strip()}
                                  for role_, cols_ in (("startup", STARTUP_COLS), ("host", HOST_COLS))}},
        "days": cfg.days,
        "startups": s.s_df.to_dict("records"),
        "hosts": s.h_df.to_dict("records"),
        "result": kept_result(s.result),
    }
    if live:
        d["statuses"], d["absent"], d["pol_notes"] = s.statuses, s.absent, s.pol_notes
    return d


# Callbacks (run before the script body, so they may reset widget state)
def cb_sample():
    set_frames(*sample_frames())
    ss().result = None
    clear_marks()


def cb_blank():
    set_frames(*blank_frames())
    ss().ev_name = "New Matching Event"
    ss().result = None
    clear_marks()


def cb_upload(role: str):
    """A file goes through the same column check as pasted cells."""
    f = ss().get(f"up_{role}")
    if not f:
        return
    try:
        book = read_book(f)
    except Exception as e:  # noqa: BLE001
        ss().flash = ("error", T("f_read_fail", f=f.name, e=e))
        return
    if len(book) == 1:
        ss().pop(f"book_{role}", None)
        ss()[f"paste_{role}"] = book_text(book, list(book))
        ss().flash = ("info", T("f_loaded_file", f=f.name))
    else:
        best = load_book(role, book, role, f"paste_{role}")
        ss().flash = ("info", T("f_loaded_tab", f=f.name, n=len(book), s=best))


def cb_paste(role: str):
    s = ss()
    df = parse_paste(s.get(f"paste_{role}", ""))
    if df is None:
        s.flash = ("error", T("f_nothing"))
        return
    out, cfg = pd.DataFrame(index=range(len(df))), current_cfg()
    for i, c in enumerate(df.columns):
        f = s.get(map_key(role, i, c), "(ignore)")
        col = df[c].reset_index(drop=True)
        if f == SPLIT_HOST:
            parts = col.map(lambda v: [x.strip() for x in str(v).split(" - ", 1)] if " - " in str(v)
                            else ["", str(v).strip()])
            out["Contact"], out["Name"] = parts.map(lambda p: p[0]), parts.map(lambda p: p[1])
        elif f != "(ignore)" and f not in out.columns:
            out[f] = col
    if "Name" not in out.columns:
        s.flash = ("error", T("f_need_name"))
        return
    words = [(v, free_cells(v, cfg)) for v, name in zip(out.pop(FREE), out["Name"]) if not is_blank(name)] if FREE in out.columns else []
    if words:
        out = out[[not is_blank(v) for v in out["Name"]]].reset_index(drop=True)
        for c in FREE_COLS:
            if c not in out.columns:    # what could not be read waits where it is asked about
                out[c] = [(v if c == "Blocked Times" else "") if got is None else got.get(c, "") for v, got in words]
    new = clean_frame(out, role)
    new = new[[not is_blank(v) for v in new["Name"]]].reset_index(drop=True)
    key_base, key_df = ("s_base", "s_df") if role == "startup" else ("h_base", "h_df")
    if s.get(f"pmode_{role}", "replace") == "add":
        old = s[key_df]
        names = {norm(v) for v in new["Name"]}
        new = pd.concat([old[[norm(v) not in names for v in old["Name"]]], new], ignore_index=True)
    s[key_base] = s[key_df] = new
    s.ver += 1
    s[f"paste_{role}"] = ""
    s.flash = ("success", T("f_imported_s" if role == "startup" else "f_imported_h", n=len(new)))
    good, left = [v for v, got in words if got], list(dict.fromkeys(str(v).strip() for v, got in words if got is None))
    if good or left:
        s.flash = ("warning" if left else "info", " ".join([s.flash[1]] + ([T("f_free", n=len(good))] if good else []) + (
            [T("f_free_left", x=md_safe(", ".join(f"'{v}'" for v in left)))] if left else [])))


def paste_box(role: str):
    s = ss()
    raw = s.get(f"paste_{role}", "")
    what = T("what_s" if role == "startup" else "what_h")
    with st.expander(T("paste_title", what=what), expanded=bool(raw)):
        st.file_uploader(T("import_file"), type=["csv", "xlsx", "xls"], key=f"up_{role}", on_change=cb_upload, args=(role,), max_upload_size=ui.MAX_UPLOAD)
        sheet_picker(role, f"paste_{role}")
        st.text_area(T("paste_label"),
                     key=f"paste_{role}", height=140,
                     placeholder="Startup\tPresenter\tSector\nFlexcuit\tMijin\tHardware")
        df = parse_paste(s.get(f"paste_{role}", ""))
        if df is None:
            return
        cols = STARTUP_COLS if role == "startup" else HOST_COLS
        opts = ["(ignore)"] + cols + [FREE] + ([SPLIT_HOST] if role == "host" else [])
        st.caption(T("rows_found", n=len(df)))
        show = {"(ignore)": T("ignore"), SPLIT_HOST: T("split_host"), FREE: T("free_words"), **{c: col_label(role, c) for c in cols}}
        taken, grid = set(), st.columns(min(4, len(df.columns)))
        for i, c in enumerate(df.columns):
            k = map_key(role, i, c)
            if k not in s:
                g = guess_field(c, role, taken)
                if role == "host" and g == "Name" and "Contact" not in taken and \
                        sum(" - " in str(v) for v in df[c]) > len(df) / 2:
                    g = SPLIT_HOST
                s[k] = g
            taken.add(s[k])
            sample = ", ".join(str(v) for v in df[c].head(2) if not is_blank(v))[:40]
            grid[i % len(grid)].selectbox(f"{c}", opts, key=k, format_func=lambda o, show=show: show.get(o, o),
                                          help=T("eg", x=sample) if sample else None)
        a, b = st.columns([2, 1])
        a.radio("mode", ["replace", "add"], horizontal=True, key=f"pmode_{role}", label_visibility="collapsed",
                format_func=lambda o: T("mode_" + o))
        b.button(T("import_n", n=len(df)), key=f"pbtn_{role}", type="primary", on_click=cb_paste, args=(role,))


def made_with(old: dict | None, cfg: EventConfig) -> EventConfig:
    """The settings to read a saved schedule with. Its meetings sit on the rounds of the day it was made for, so when
    the times were changed afterwards the old ones count until the schedule is made again."""
    try:
        was = EventConfig(**(old or {}))
    except TypeError:   # saved by an older version
        return cfg

    def rounds(c: EventConfig) -> tuple:
        return len(c.days), c.start, c.end, c.interval, c.buffer, c.lunch_start, c.lunch_end
    return cfg if not old or rounds(was) == rounds(cfg) else replace(was, name=cfg.name, tz=cfg.tz, names=cfg.names)


def load_project(data: dict, live: bool = True) -> None:
    """Restore an event from project_dict() output (a project file or the team workspace)."""
    days = pd.DataFrame({"Label": [d["label"] for d in data["days"]],
                         "Date": [date.fromisoformat(d["date"]) if d.get("date") else None
                                  for d in data["days"]]})
    set_frames(days, clean_frame(pd.DataFrame(data.get("startups", [])), "startup"),
               clean_frame(pd.DataFrame(data.get("hosts", [])), "host"), data.get("config"))
    res = data.get("result")
    if res and res.get("meetings"):
        res = dict(res)
        cfg = made_with(res.get("cfg"), current_cfg())
        res["cfg"] = asdict(cfg)
        res["s_df"], res["h_df"] = ss().s_df, ss().h_df
        res["hash"] = frames_hash(cfg, ss().s_df, ss().h_df)
        res["id"] = int(_time.time() * 1000)
        res.setdefault("message", "")
        res.setdefault("wall", 0.0)
        slots_ = build_slots(cfg)
        rounds = {x.k for x in slots_}
        lost = [m for m in res["meetings"] if m["k"] not in rounds]
        if lost:   # no round to sit on: they wait under Unplaced instead of stopping the page
            res["meetings"] = [m for m in res["meetings"] if m["k"] in rounds]
            res["parked"] = list(res.get("parked") or []) + [
                asdict(Meeting(min(m["day"], len(cfg.days) - 1), -1, 0, 0, m["startup"], m["host"])) for m in lost]
        res["polish"] = [p for p in res.get("polish") or [] if p["k"] in rounds]
        st_, _ = parse_parties(ss().s_df, "startup", cfg.labels)
        ho_, _ = parse_parties(ss().h_df, "host", cfg.labels)
        res["issues"] = validate(cfg, slots_, st_, ho_, [Meeting(**m) for m in res["meetings"]],
                                 res.get("packing", "soft"), [Polish(**p) for p in res.get("polish", [])])
        ss().result = res
    else:
        ss().result = None
    if live:
        ss().statuses, ss().absent, ss().pol_notes = (data.get(k) or {} for k in ("statuses", "absent", "pol_notes"))


def cb_project(key: str = "up_project"):
    f = ss().get(key)
    if not f:
        return
    try:
        data = json.loads(f.getvalue().decode("utf-8"))
        load_project(data)
        if data.get("directory") and not store():
            init_dir()
            for k, doc in data["directory"].items():
                if k in DIR_FIELDS:
                    dir_load_doc(k, doc)
        if data.get("program_docs") and not store():
            ss().local_docs = data["program_docs"]
            for k in ("pg_w", "ik_w", "rp_w", "pg_open", "_pg_cache", "pf_hist"):   # open documents start over
                ss().pop(k, None)
        ss().pf_gen = ss().get("pf_gen", 0) + 1
        ss().flash = ("success", T("f_loaded_project", f=f.name))
    except Exception as e:  # noqa: BLE001
        ss().flash = ("error", T("f_project_fail", e=e))


# --------------------------------------------------------------------------------------
# Team workspace: shared database + login (active when [database] url is in secrets)
# --------------------------------------------------------------------------------------
def _secret(section: str, key: str | None = None, default=None):
    try:
        sec = st.secrets[section]
        return sec if key is None else sec.get(key, default)
    except Exception:  # noqa: BLE001  (no secrets file, or section missing)
        return default


@st.cache_resource(show_spinner=False)
def get_store(url: str, rev: int = 2) -> Store:
    """One connection pool for everyone. rev changes when Store itself changes, so a redeploy builds a new
    one instead of keeping the old object."""
    return Store(url)


import store as _store_mod   # noqa: E402
_DB_FAIL = _store_mod.FAILS   # a failed connection is not tried again on every click (app.py reruns, store.py stays)


def store() -> Store | None:
    url = _secret("database", "url")
    if not url:
        return None
    hit = _DB_FAIL.get(url)
    if hit and _time.time() - hit[0] < 60:   # retrying at once would only get the pooler to block us longer
        ss().db_error = hit[1]
        return None
    try:
        S = get_store(url, 2)
        _DB_FAIL.pop(url, None)
        ss().pop("db_error", None)
        return S
    except Exception as e:  # noqa: BLE001
        msg = db_error_text(e)
        _DB_FAIL[url] = (_time.time(), msg)
        ss().db_error = msg
        return None


def db_error_text(e: Exception) -> str:
    """The reason in plain words, without the address (it holds the password)."""
    raw = str(getattr(e, "orig", None) or e)
    low = raw.lower()
    if "password authentication failed" in low or "auth_error" in low or "authentication" in low:
        return T("db_err_password")
    if "circuit breaker" in low or "temporarily blocked" in low:
        return T("db_err_blocked")
    if "could not translate host" in low or "name or service not known" in low or "nodename" in low:
        return T("db_err_host")
    if "timeout" in low or "timed out" in low:
        return T("db_err_timeout")
    return re.sub(r"postgres(ql)?(\+\w+)?://\S+", "postgresql://…", raw.splitlines()[0])[:200]


def db_banner() -> None:
    """The team database is set up but cannot be reached: say so on every page, and that work stays in this
    browser for now, instead of quietly working as personal mode."""
    if _secret("database", "url") and not store():
        st.error(T("db_down", e=ss().get("db_error", "")), icon=":material/cloud_off:")


# ---------------------------------------------------------------- view only by default (team workspace)
# Who can change things. The team workspace opens in view mode, so a stray click changes nothing, and the Edit
# button at the top right switches to editing. With Google sign-in that one click is enough: whoever got past
# sign-in may edit. Without it, [access] edit_passcode (if set) is asked first. [access] editors = ["a@x.com",
# "yourcompany.com", ...] open in edit mode straight away (an entry with nothing before the @ is a whole domain).
def edit_passcode() -> str:
    return "" if auth_on() else str(_secret("access", "edit_passcode") or "")


def is_editor(email: str) -> bool:
    eds = _secret("access", "editors")
    if not (eds and email):
        return False
    if isinstance(eds, str):
        eds = [e for e in re.split(r"[,\s]+", eds) if e]
    email = email.lower()
    for e in (str(x).strip().lower() for x in eds):
        if e == email or ("@" not in e.lstrip("@") and email.split("@")[-1] == e.lstrip("@")):
            return True
    return False


def can_edit() -> bool:
    if not store():
        return True                      # personal mode: the data lives in this browser only
    if ss().get("edit_ok"):
        return True
    if ss().get("_edit_locked"):
        return False
    return auth_on() and is_editor(_user_field("email"))


def viewer() -> bool:
    return bool(ss().get("_viewer"))


def cb_edit_start():
    ss().edit_ok, ss().edit_at = True, _time.time()
    ss()._edit_locked = False


def edit_on() -> bool:
    """Start editing for a screen whose whole point is a change; False where a passcode has to be typed first."""
    if can_edit():
        return True
    if not store() or edit_passcode():
        return False
    cb_edit_start()
    return True


def cb_edit_unlock():
    if str(ss().get("edit_pass") or "") == edit_passcode() and edit_passcode():
        cb_edit_start()
        ss().flash = ("success", T("edit_on"))
    else:
        ss().edit_wrong = True
    ss().pop("edit_pass", None)


def cb_edit_lock():
    ss().edit_ok = False
    ss()._edit_locked = True


# Callbacks that only change what is shown, so they stay clickable for viewers.
VIEW_SAFE = {"cb_more", "cb_dir_pick", "cb_pf_more", "cb_or_pick", "cb_dir_clear", "cb_lang", "cb_open", "cb_close", "cb_pick",
             "cb_edit_start", "cb_edit_unlock", "cb_edit_lock", "dir_commit", "page_switched", "cb_section", "cb_tab", "cb_floor", "cb_summary", "cb_door", "cb_hello", "cb_send"}
VIEW_SAFE_KEYS = ("dir_q_", "dir_bk_", "edit_pass", "pf_lang_view", "dir_tag_", "dir_stage_", "or_sender", "or_booths",
                  "ppl_q", "ppl_sender", "sd_find_", "fr_ck_")
RO_INPUTS = ("text_input", "text_area", "number_input", "date_input", "time_input", "data_editor",
             "file_uploader", "checkbox", "toggle", "color_picker", "slider", "select_slider")
RO_REV = 4


def install_view_only() -> None:
    """Grey out, for viewers, every input in the app and every button whose callback changes data, in one
    place, so no page has to remember to. Installed once per process; a newer RO_REV replaces an older one."""
    from streamlit.delta_generator import DeltaGenerator as DG
    DG._cohort_safe = (frozenset(VIEW_SAFE), tuple(VIEW_SAFE_KEYS))   # read on every call, so edits here apply at once
    if getattr(DG, "_cohort_ro", None) == RO_REV:
        return
    for name in RO_INPUTS + ("button",):        # take back an older version first
        f = getattr(DG, name)
        while hasattr(f, "__wrapped__"):
            f = f.__wrapped__
        setattr(DG, name, f)

    def ro_now() -> bool:
        try:
            return bool(st.session_state.get("_viewer"))
        except Exception:  # noqa: BLE001
            return False

    def make(name: str, orig):
        def wrapped(self, *a, **k):
            if ro_now():
                safe, safe_keys = getattr(DG, "_cohort_safe", (frozenset(), ()))
                key = str(k.get("key") or "")
                if name == "button":
                    cb = k.get("on_click")
                    if callable(cb) and getattr(cb, "__name__", "") not in safe:
                        k["disabled"] = True
                elif not key.startswith(safe_keys):
                    k["disabled"] = True
                    if name == "data_editor":   # and no empty last row to type in
                        k["num_rows"] = "fixed"
            return orig(self, *a, **k)
        wrapped.__wrapped__ = orig
        wrapped.__name__ = name
        return wrapped

    for name in RO_INPUTS + ("button",):
        setattr(DG, name, make(name, getattr(DG, name)))
        setattr(st, name, getattr(st._main, name))
    DG._cohort_ro = RO_REV


def top_bar(ready: bool) -> None:
    """Top right: Edit or Done, the way a phone app switches between looking and changing, and the language."""
    with st.container(key="topbar", horizontal=True, vertical_alignment="center", width="content"):
        if ready and store():
            if can_edit():
                st.button(T("mode_to_view"), key="edit_lock", type="tertiary", help=T("mode_edit"), on_click=cb_edit_lock)
            elif edit_passcode():
                with st.popover(T("mode_to_edit"), type="tertiary", help=T("mode_view")):
                    st.caption(T("edit_need"))
                    st.text_input(T("edit_pass"), type="password", key="edit_pass", label_visibility="collapsed",
                                  placeholder=T("edit_pass"))
                    st.button(T("edit_go"), key="edit_go", type="primary", on_click=cb_edit_unlock, width="stretch")
                    if ss().pop("edit_wrong", False):
                        st.error(T("pass_wrong"))
            else:
                st.button(T("mode_to_edit"), key="edit_start", type="tertiary", help=T("mode_view"), on_click=cb_edit_start)
        st.menu_button("Language", list(LANGS), key="lang_menu", on_click=cb_lang, icon=":material/language:", type="tertiary",
                       format_func=lambda k: f"{LANGS[k]}  ✓" if k == lang() else LANGS[k])
        st.html(ui.MENU_JS, unsafe_allow_javascript=True)


def auth_on() -> bool:
    a = _secret("auth")
    return bool(a) and bool(a.get("client_id") or any(isinstance(v, dict) for v in dict(a).values()))


def me() -> str:
    return ss().get("user_name") or "someone"


def _user_field(name: str) -> str:
    try:
        return str(getattr(st.user, name, None) or st.user.get(name) or "")
    except Exception:  # noqa: BLE001
        return ""


def email_allowed(email: str) -> bool:
    doms = [str(d).lower().lstrip("@") for d in (_secret("access", "allowed_domains") or [])]
    emails = [str(e).lower() for e in (_secret("access", "allowed_emails") or [])]
    if not doms and not emails:
        return True
    return email in emails or email.split("@")[-1] in doms


def _pass_doc_id(email: str) -> str:
    return "pass:" + hashlib.sha1(email.encode("utf-8")).hexdigest()[:16]


def pass_remembered(email: str) -> bool:
    """A Google account outside the allowed list that gave the team passcode once, remembered for good."""
    if ss().get("_pass_ok_for") == email:
        return True
    S = store()
    if not (S and email and _secret("access", "passcode")):
        return False
    try:
        ok = bool(S.doc_get("settings", _pass_doc_id(email)))
    except Exception:  # noqa: BLE001
        ok = False
    if ok:
        ss()._pass_ok_for = email
    return ok


def cb_outside_pass(email: str):
    if str(ss().get("outside_pass") or "") == str(_secret("access", "passcode") or "\0"):
        try:
            store().doc_put("settings", _pass_doc_id(email), canon({"email": email, "at": _time.time()}), 0,
                            email, name="passcode given")
        except Exception:  # noqa: BLE001
            pass
        ss()._pass_ok_for = email
    else:
        ss()._pass_wrong = True


def gate_ready() -> bool:
    """Is this person already through the login / passcode? (no UI)"""
    if not store():
        return True
    if auth_on():
        if not getattr(st.user, "is_logged_in", False):
            return False
        email = _user_field("email").lower()
        if not (email_allowed(email) or pass_remembered(email)):
            return False
        ss().user_name = _user_field("name") or email
        return True
    pc = _secret("access", "passcode")
    return not ((pc and not ss().get("pass_ok")) or not ss().get("user_name"))


def gate() -> bool:
    """Login (Google) or team passcode before the shared workspace opens."""
    if not store():
        return True

    def box():
        """The mark, the app's name and one white card below them, centred."""
        with st.container(key="gate", horizontal_alignment="center"):
            st.image(str(BRAND / "mark.png"), width=64)
            ui.title(APP_TITLE, T("ws_signin"))
            return ui.card("gate", width=380)

    if auth_on():
        if not getattr(st.user, "is_logged_in", False):
            with box():
                st.caption(T("login_needed"))
                st.button(T("login_google"), type="primary", on_click=st.login, width="stretch")
            return False
        email = _user_field("email").lower()
        if not (email_allowed(email) or pass_remembered(email)):
            with box():
                if _secret("access", "passcode"):   # any Google account may come in with the team passcode, once
                    st.caption(T("outside_pass", email=email))
                    st.text_input(T("passcode"), type="password", key="outside_pass")
                    st.button(T("enter"), type="primary", width="stretch", on_click=cb_outside_pass, args=(email,))
                    if ss().pop("_pass_wrong", False):
                        st.error(T("pass_wrong_only"))
                else:
                    st.error(T("not_allowed", email=email))
                st.button(T("logout"), on_click=st.logout, type="tertiary")
            return False
        ss().user_name = _user_field("name") or email
        return True
    pc = _secret("access", "passcode")
    if (pc and not ss().get("pass_ok")) or not ss().get("user_name"):
        with box().form("enter_ws", border=False):
            v = st.text_input(T("passcode"), type="password") if pc and not ss().get("pass_ok") else None
            n = st.text_input(T("your_name"), value=ss().get("user_name", ""))
            if st.form_submit_button(T("enter"), type="primary", width="stretch"):
                if (v is None or v == str(pc)) and n.strip():
                    ss().pass_ok, ss().user_name = True, n.strip()
                    st.rerun()
                st.error(T("pass_wrong"))
        return False
    return True


def canon(d: dict) -> str:
    return json.dumps(d, sort_keys=True, default=str)


# ---------- pick up where you left off ----------
# Each person's last page, program, matching event and language, kept in the database under their Google
# email (or the name typed at the gate), so opening the app later lands back where they were.

PHONE = re.compile(r"iPhone|iPod|Android.+Mobile|Mobile.+Firefox")
EDIT_KEEP = 12 * 3600   # editing stays on for a working day, also after the phone was asleep


def _place_id() -> str:
    """Where this person's last place is kept: one for the phone, one for the computer."""
    who = (_user_field("email") if auth_on() else "") or (ss().get("user_name") or "")
    who = who.strip().lower()
    if not who:
        return ""
    phone = PHONE.search(str(st.context.headers.get("User-Agent") or ""))
    return "user:" + hashlib.sha1(who.encode("utf-8")).hexdigest()[:16] + (":phone" if phone else "")


def place_restore(nav) -> None:
    """Once per visit, right after sign-in: go back to the last place. A link that names a place wins."""
    if ss().get("_place_done"):
        return
    ss()._place_done = True
    S, pid = store(), _place_id()
    if not S or not pid:
        return
    try:
        row = S.doc_get("settings", pid)
        place = json.loads(row["data"]) if row else {}
    except Exception:  # noqa: BLE001
        return
    ss()._place_saved, ss().hello_done = canon(place), bool(place.get("hello"))
    if _time.time() - (place.get("edit") or 0) < EDIT_KEEP and not edit_passcode():
        ss().edit_ok, ss().edit_at = True, place["edit"]
    if place.get("event"):
        ss().ev_want = place["event"]
    other = place.get("lang") in LANGS and not st.query_params.get("lang") and place["lang"] != lang()
    if other:       # whatever page the link names, as after a reload of the on-site page
        ss().lang = place["lang"]
    if st.query_params.get("program") or (getattr(nav, "url_path", "") or "programs") != "programs":
        if other:   # the menu is drawn already, in the other language
            st.rerun()
        return
    if place.get("program"):
        ss().pg_open, ss().pg_closed = place["program"], False
        st.query_params["program"] = place["program"]
    page = place.get("page")
    if page in ("companies", "matching", "onsite") and page in PAGES:
        st.switch_page(PAGES[page])
    if other:
        st.rerun()


def place_save(nav) -> None:
    """Remember where this person is now. Writes only when the place changed."""
    S, pid = store(), _place_id()
    if not S or not pid:
        return
    here = getattr(nav, "url_path", "") or "programs"
    place = {"page": here, "program": ss().get("pg_open") or "", "event": ss().get("event_id") or ss().get("ev_want") or "",
             "lang": lang(), "edit": int(ss().get("edit_at") or 0) if ss().get("edit_ok") else 0}
    if ss().get("hello_done"):
        place["hello"] = 1
    c = canon(place)
    if c == ss().get("_place_saved"):
        return
    try:
        v = S.doc_version("settings", pid)
        if S.doc_put("settings", pid, c, v, me(), name="last place") is not None:
            ss()._place_saved = c
    except Exception:  # noqa: BLE001
        pass   # remembering the place is a convenience; never stop the app for it


def marks() -> dict:
    """The kinds of marks kept per meeting in the shared database, and where this session holds them."""
    return {"status": ss().statuses, "absent": ss().absent, "note": ss().pol_notes}


def items_map() -> dict:
    return {(k, kind): v for kind, held in marks().items() for k, v in held.items() if v and (kind != "status" or v in STATUSES)}


def open_event(eid: str) -> bool:
    """Load a shared event into this session (safe to call from callbacks and before widgets render)."""
    S = store()
    row = S.get(eid) if S else None
    if not row or row.get("archived"):
        ss().flash = ("error", T("ws_missing"))
        ss().event_id = None
        return False
    old = ss().get("result") if ss().get("event_id") == eid else None
    load_project(json.loads(row["data"]), live=False)
    if old and ss().result:   # the same event again: the board on screen stays, so an edit on its way still counts
        ss().result.update({k: old[k] for k in ("id", "applied", "sum_applied", "seen", "last") if k in old})
        ss().result["version"] = f"py-load-{int(_time.time() * 1000)}"
    ss().ev_base, ss().floor_lists = json.loads(row["data"]), False
    items = S.items(eid)
    clear_marks()
    for r in items:
        if r["value"] and r["kind"] in marks() and (r["kind"] != "status" or r["value"] in STATUSES):
            marks()[r["kind"]][r["item_id"]] = r["value"]
    ss().items_synced = items_map()
    ss().items_t = max([r["updated_at"] for r in items], default=0.0)
    if ss().get("event_id") != eid:
        ss().packing_mode, ss().before = (ss().result or {}).get("packing"), None
    ss().event_id, ss().ev_version = eid, row["version"]
    ss().ev_by, ss().ev_at = row.get("updated_by") or "", row.get("updated_at") or 0
    ss().saved_hash, ss().ev_read = None, canon(kept_result(ss().result))   # the first run after loading sets the baseline
    ss().ev_pick = eid
    return True


def cb_pick():
    if ss().get("ev_pick") and ss().ev_pick != ss().get("event_id"):
        open_event(ss().ev_pick)


def cb_new():
    S, s = store(), ss()
    name = (s.get("new_ev_name") or "").strip() or T("ws_new")
    src = s.get("new_ev_from", "blank")
    if src == "copy":
        d = project_dict(live=False)
    else:
        set_frames(*(sample_frames() if src == "sample" else blank_frames()))
        s.result = None
        clear_marks()
        d = project_dict(live=False)
        if src == "blank" and st.context.timezone in TIMEZONES:
            d["config"]["tz"] = st.context.timezone
    d["config"]["name"] = name
    eid, _ = S.create(name, canon(d), me())
    open_event(eid)
    s.new_ev_name, s.new_ev = "", False     # the menu it was typed in closes
    s.flash = ("success", T("ws_created"))


def cb_archive():
    S, eid = store(), ss().get("event_id")
    if S and eid and ss().get("del_confirm"):
        S.archive(eid, me())
        ss().event_id, ss().del_confirm = None, False


def event_names(events: list) -> dict:
    """id -> name of the shared events, in the order given. Two with the same name are numbered from the oldest."""
    old = sorted(events, key=lambda e: e.get("created_at") or 0)
    names = ui.distinct({e["id"]: e["name"] or T("ws_new") for e in old})
    return {e["id"]: names[e["id"]] for e in events}


def workspace_bar():
    """The page title, with the open event beside it. A new event and everything rare sit behind buttons."""
    S, s = store(), ss()
    names = event_names(S.list_events() if S else [])
    team, down = s.get("event_id") in names, not S and bool(_secret("database", "url"))
    if down:
        st.error(T("ws_db_error", e=s.get("db_error", "")))
    note = T("ws_saved", when=ui.when(s.get("ev_at") or _time.time()), who=s.get("ev_by") or "-") if team else \
        "" if S or down else T("ws_off")
    top = st.container(horizontal=True, horizontal_alignment="distribute", vertical_alignment="center")
    ui.title(T("nav_matching"), note, where=top)
    acts = top.container(key="ev_bar", horizontal=True, vertical_alignment="center", width="content")
    if team:
        s.ev_pick = s.event_id
        acts.selectbox(T("ws_event"), list(names), format_func=lambda i: names.get(i, "?"), key="ev_pick",
                       on_change=cb_pick, label_visibility="collapsed", width=300)
        if not viewer():
            with acts.popover(T("ws_new"), key="new_ev", on_change="rerun"):
                st.text_input(T("ws_new_name"), key="new_ev_name")
                st.radio("from", ["blank", "sample", "copy"], key="new_ev_from", label_visibility="collapsed",
                         format_func=lambda o: T("ws_from_" + o))
                st.button(T("ws_create"), type="primary", on_click=cb_new)
    with acts.popover("", icon=":material/more_horiz:", help=T("ws_more"), key="dots_ev"):
        ui.head(T("ws_file"), T("ws_file_cap"))
        st.download_button(T("save_project"), project_json(), "cohort_backup.json", "application/json", on_click="ignore")
        if not viewer():
            st.file_uploader(T("open_project"), type=["json"], key="up_project", on_change=cb_project,
                             label_visibility="collapsed", max_upload_size=ui.MAX_UPLOAD)
            if not S:   # in the team workspace, new events come from the button beside this one
                st.button(T("load_sample"), on_click=cb_sample)
                st.button(T("start_blank"), on_click=cb_blank)
        if team and not viewer():
            ui.head(T("ws_delete"))
            st.checkbox(T("ws_delete_confirm"), key="del_confirm")
            st.button(T("ws_delete"), key="red_ev", on_click=cb_archive, disabled=not s.get("del_confirm"))


def autosave(settings: bool = True):
    """Runs at the end of every rerun: saves the event if it changed, then pushes status / note changes.
    settings=False saves the schedule alone, and the lists when somebody said on the floor that they cannot come: that
    screen shows no settings and so cannot have changed them."""
    S, eid = store(), ss().get("event_id")
    if not S or not eid or viewer():
        return
    d = project_dict(live=False)
    if not settings and ss().get("ev_base"):
        d = {**ss().ev_base, **{k: d[k] for k in ("result",) + (("startups", "hosts") if ss().get("floor_lists") else ())}}
    txt = canon(d)
    h = hashlib.sha1(txt.encode()).hexdigest()
    again = False
    if ss().get("saved_hash") is None:   # just opened: the settings as the page shows them, the schedule as it was read
        first = txt
        if ss().get("ev_read") and (not settings or canon(d["result"]) != ss().ev_read):   # a change may have come with the same run
            first = canon({**(d if settings else ss().ev_base), "result": json.loads(ss().ev_read)})
        ss().saved_hash, ss().ev_base = hashlib.sha1(first.encode()).hexdigest(), json.loads(first)
    if h != ss().saved_hash:
        v = S.save(eid, d["config"]["name"], txt, ss().ev_version, me())
        if v:
            ss().ev_version, ss().saved_hash, ss().ev_by, ss().ev_at = v, h, me(), _time.time()
            ss().ev_base, ss().on_tries = json.loads(txt), 0
        elif not settings and floor_again():
            st.rerun()
        else:
            again = merge_save(S, eid, json.loads(txt), h)
    cur, old = items_map(), ss().get("items_synced", {})
    rows = [(k[0], k[1], v) for k, v in cur.items() if old.get(k) != v] + \
           [(k[0], k[1], "") for k in old if k not in cur]
    if rows:
        S.put_items(eid, rows, me())
        ss().items_synced = cur
    if again:   # after the statuses are saved: opening the event again reads them back
        st.rerun()


def floor_again() -> bool:
    """On the floor, when somebody else saved first: the steps of this run are taken back and done again on the new version,
    where each one fits or is refused as a whole. After three tries in a row the two versions are merged instead."""
    s = ss()
    batch, s.on_batch = s.get("on_batch") or [], []
    s.on_tries = s.get("on_tries", 0) + 1
    if not batch or s.on_tries > 3:
        s.on_tries = 0
        return False
    s.on_done, s.on_refused = [i for i in s.on_done if i not in batch], [x for x in s.on_refused if x[0] not in batch]
    s.pending_reload = ("again", "")
    return True


def merge_save(S: Store, eid: str, mine: dict, h: str) -> bool:
    """Somebody else saved first: put what changed here on top of their version. True when the event has to be
    opened again to show the result."""
    base = ss().get("ev_base") or mine
    for _ in range(4):
        row = S.get(eid)
        if not row or row.get("archived"):
            break
        theirs = json.loads(row["data"])
        if theirs == mine:
            ss().ev_version, ss().saved_hash, ss().ev_base = row["version"], h, mine
            return False
        doc, lost = eventmerge.merge_event(base, mine, theirs)
        if doc == theirs or S.save(eid, doc["config"]["name"], canon(doc), row["version"], me()):
            ss().pending_reload = ("conflict" if lost else "merged", row.get("updated_by") or "")
            return True
    ss().pending_reload = ("conflict", "")
    return True


def pull_marks() -> bool:
    """Take in the statuses and notes that others set since the last look. True when that changed something here."""
    S, eid = store(), ss().get("event_id")
    new = S.items(eid, ss().get("items_t", 0.0)) if S and eid else []
    if not new:
        return False
    ss().items_t = max(r["updated_at"] for r in new)
    synced, changed = ss().setdefault("items_synced", {}), False
    for r in new:
        target, val = marks().get(r["kind"]), r["value"]
        if target is None:
            continue
        if target.get(r["item_id"], "") != val:
            changed = True
            if val:
                target[r["item_id"]] = val
            else:
                target.pop(r["item_id"], None)
        if val:
            synced[(r["item_id"], r["kind"])] = val
        else:
            synced.pop((r["item_id"], r["kind"]), None)
    return changed


@st.fragment(run_every=10)
def live_sync():
    """Every 10 s: pick up other people's saves and status changes."""
    keep_widget_state()
    S, eid = store(), ss().get("event_id")
    if not S or not eid:
        return
    h = S.head(eid)
    if not h or h.get("archived"):
        return
    if h["version"] > ss().get("ev_version", 0):
        ss().pending_reload = ("remote", h.get("updated_by") or "")
        st.rerun(scope="app")
    if pull_marks():
        if ss().get("result"):
            ss().result["version"] = f"py-sync-{int(_time.time() * 1000)}"
        st.rerun(scope="app")


# --------------------------------------------------------------------------------------
# Drag-and-drop board (custom component in ./board)
# --------------------------------------------------------------------------------------
def cb_practice_edit(key: str, ids: list[str]):
    """Status / note edits in the pitching practice table. Bumping the version reloads the board."""
    s = ss()
    for i, ch in s[key].get("edited_rows", {}).items():
        if i >= len(ids):
            continue
        pid = ids[i]
        if "Status" in ch:
            if ch["Status"] in STATUSES:
                s.statuses[pid] = ch["Status"]
            else:
                s.statuses.pop(pid, None)
        if "Focus / Mentor Note" in ch:
            v = (ch["Focus / Mentor Note"] or "").strip()
            if v:
                s.pol_notes[pid] = v
            else:
                s.pol_notes.pop(pid, None)
    if s.result:
        s.result["version"] = f"py-{int(_time.time() * 1000)}"


_MAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")


def meeting_contacts(startups, hosts) -> dict:
    """How to reach each side of a meeting, from the Companies directory, matched by name. For a partner with
    several people in the directory, the person named in the event comes first."""
    def nm(v):
        return org_short(v).casefold()

    def index(kind, *cols):
        out = defaultdict(list)
        for x in dir_rows(kind):
            for k_ in {nm(x.get(c)) for c in cols} - {""}:
                out[k_].append(x)
        return out

    def card(x, **more):
        mail, li = _MAIL.search(str(x.get("Email") or "")), str(x.get("LinkedIn") or "").strip()
        if re.match(r"(?:www\.)?linkedin\.com/", li, re.I):
            li = "https://" + li
        d = {"contact": x.get("Contact"), "email": mail.group(0) if mail else "", "phone": x.get("Phone"),
             "linkedin": li if li.lower().startswith("https://") else "", **more}
        return {k_: str(v).strip() for k_, v in d.items() if str(v or "").strip()}

    sd, hd = index("startup", "Company (EN)", "Company (KR)"), index("partner", "Organisation")
    out = {"startup": {}, "host": {}}
    for x in startups:
        r = next(iter(sd.get(nm(x.name), [])), {})
        out["startup"][x.name] = card(r, kr=r.get("Company (KR)"), intro=r.get("One-liner"),
                                      introKr=r.get("One-liner (KR)"), tags=x.domain_text)
    for h in hosts:
        hits, person = hd.get(nm(h.name), []), str(h.contact or "").strip().casefold()
        named = [x for x in hits if person and str(x.get("Contact") or "").strip().casefold() == person]
        r = (named or ([] if person and any(x.get("Contact") for x in hits) else hits) or [{}])[0]
        out["host"][h.name] = card(r, title=r.get("Title"), **({"contact": h.contact} if h.contact else {}))
    return out


def board_payload(day, cfg, slots, startups, hosts, r) -> dict:
    ds = [x for x in slots if x.day == day]
    polish = [Polish(**p) for p in r.get("polish", [])]
    rows = []
    for row in day_rows(day, cfg, slots, startups, hosts, []):
        if row["lunch"]:
            rows.append({"kind": "lunch", "label": T("lunch_row"), "time": row["time"].replace("–", " – ")})
        elif row.get("divider"):
            rows.append({"kind": "divider", "label": row["label"], "time": ""})
        elif row.get("tables") is not None:
            rows.append({"kind": "slot", "k": row["slot"].k, "start": row["start"], "end": row["end"],
                         "session": row["session"]})
    hcol = host_colors(hosts)
    prior = defaultdict(int)
    for p in polish:
        if p.day < day:
            prior[p.startup] += 1
    day_pol = [p for p in polish if p.day == day]
    other_n = defaultdict(int)
    for m in r["meetings"]:
        if m["day"] != day:
            other_n[m["startup"]] += 1
    return {
        "version": r.get("version") or f"py-{r['id']}",
        "day": day, "tables": cfg.tables, "tz": cfg.tz, "date": str(cfg.day_date(day) or ""),
        "rows": rows, "sessions": cfg.session_list(),
        "startups": [{"name": x.name, "priority": x.priority, "presenter": x.presenter,
                      "avail": [z.k for z in ds if x.available(z)],
                      "no": [h.name for h in hosts if not compatible(x, h)],
                      "noWhy": {h.name: mismatch(x, h) for h in hosts if not compatible(x, h)},
                      "pref": [h.name for h in hosts if prefers(h, x)],
                      "tags": x.domain_text, "otherN": other_n[x.name]}
                     for x in startups if not x.absent],
        # pairs already scheduled on other days (each startup meets a partner once)
        "other": {**{f"{m['startup']}|{m['host']}": "-" for m in r.get("parked", []) if m["day"] != day},
                  **{f"{m['startup']}|{m['host']}": f"{day_text(cfg, m['day'], True)} {fmt(m['start'])}"
                     for m in r["meetings"] if m["day"] != day}},
        "hosts": [{"name": h.name, "contact": h.contact, "color": hcol[h.name],
                   "avail": [z.k for z in ds if h.available(z)], "kind": h.kind, "only": h.only_text,
                   "prefer": h.prefer_text, "maxM": h.max_m} for h in hosts],
        "meetings": [{"id": f"{m['startup']}|{m['host']}", "startup": m["startup"], "host": m["host"],
                      "k": m["k"], "table": m["table"], "lock": bool(m.get("lock"))}
                     for m in r["meetings"] if m["day"] == day],
        "parked": [{"id": f"{m['startup']}|{m['host']}", "startup": m["startup"], "host": m["host"],
                    "k": None, "table": 0, "lock": False} for m in r.get("parked", []) if m["day"] == day],
        "polish": [{"id": p.pid, "startup": p.startup, "k": p.k, "note": ss().get("pol_notes", {}).get(p.pid, "")}
                   for p in day_pol],
        "polOn": day in cfg.pol_days or bool(day_pol),
        "polOk": [z.k for z in ds if cfg.polish_ok(z)], "polCap": max(1, cfg.pol_cap),
        "polPrior": dict(prior), "statuses": dict(ss().statuses),
        "notes": attendance_notes(cfg, startups),
        "names": {k_: (cfg.names or {}).get(k_) or T(f"nm_{k_}") for k_ in DEFAULT_NAMES},
        "lang": lang(), "ro": viewer(),
        "contacts": meeting_contacts(startups, hosts), "eventName": cfg.name,
        "sender": me() if me() != "someone" else "",
    }


def board_state(r, day: int) -> dict:
    """What the board of one day shows, to compare with later."""
    return copy.deepcopy({**{k: [m for m in r.get(k, []) if m["day"] == day] for k in eventmerge.LISTS},
                          "statuses": dict(ss().statuses)})


def board_seen(r, day: int, version: str) -> None:
    """Remember what was sent to the board under this version. An edit names the version it started from."""
    seen = r.setdefault("seen", {}).setdefault(day, {})
    if version not in seen:
        seen[version] = board_state(r, day)
        for old in list(seen)[:-8]:
            del seen[old]


def board_base(r, day: int, val: dict) -> dict | None:
    """The state the board's edits started from: its last edit handled here, else what it was sent."""
    last = r.get("last", {}).get(day)
    if last and last["base"] == val.get("base"):
        return last["state"]
    return r.get("seen", {}).get(day, {}).get(val.get("base"))


def apply_board(r, cfg, slots, startups, hosts, day, val) -> bool:
    """Take the edits made on the board (moves, pushes, statuses) into the stored result."""
    if viewer() or not isinstance(val, dict) or val.get("day") != day or not val.get("version"):
        return False
    if val["version"] == r.get("version") or val["version"] in r.get("applied", []):
        return False
    r.setdefault("applied", []).append(val["version"])
    sl = {x.k: x for x in slots if x.day == day}
    base, now_ = board_base(r, day, val), board_state(r, day)
    kept = [m for m in r["meetings"] if m["day"] != day]
    seat = {(m["startup"], m["host"]): (m["start"], m["end"], m["table"]) for m in r.get("parked", []) + r["meetings"] if m["day"] == day}
    new = [asdict(Meeting(day, x["k"], sl[x["k"]].start, sl[x["k"]].end, x["startup"], x["host"],
                          int(x.get("table") or 0), bool(x.get("lock"))))
           for x in val.get("meetings", []) if x.get("k") in sl]
    r["meetings"] = sorted(kept + new, key=lambda m: (m["k"], m["table"]))
    r["parked"] = [m for m in r.get("parked", []) if m["day"] != day] + [
        asdict(Meeting(day, -1, a, b, x["startup"], x["host"], t)) for x in val.get("parked", [])
        for a, b, t in [seat.get((x["startup"], x["host"]), (0, 0, 0))]]   # where it was taken from: the empty seat shows on the floor
    pol = [Polish(**p) for p in r.get("polish", []) if p["day"] != day] + [
        Polish(day, x["k"], sl[x["k"]].start, sl[x["k"]].end, x["startup"])
        for x in val.get("polish", []) if x.get("k") in sl]
    r["polish"] = [asdict(p) for p in number_polish(pol)]
    ss().statuses = {k: v for k, v in (val.get("statuses") or {}).items() if v in STATUSES}
    ss().absent.update({k: v for k, v in (val.get("absent") or {}).items() if v in ("s", "h")})
    r["version"] = val["version"]
    sent = board_state(r, day)
    r.setdefault("last", {})[day] = {"base": val.get("base"), "state": sent}
    if base and base != now_:
        # a change from another device came in after the board was drawn: keep both, or theirs if they do not fit
        got = eventmerge.merge_schedule(base, sent, now_)
        for k in eventmerge.LISTS:
            r[k] = [m for m in r.get(k, []) if m["day"] != day] + (got or now_)[k]
        r["polish"] = [asdict(p) for p in number_polish([Polish(**p) for p in r["polish"]])]
        ss().statuses = programs.merge3(base["statuses"], sent["statuses"], now_["statuses"])[0]
        r["version"] = f"py-merge-{int(_time.time() * 1000)}"
        if got is None:
            ss().flash = ("warning", T("ws_conflict", who="?"))
    r["issues"] = validate(cfg, slots, startups, hosts, [Meeting(**m) for m in r["meetings"]],
                           r.get("packing", "soft"), [Polish(**p) for p in r["polish"]])
    return True


def day_text(cfg: EventConfig, d: int, short: bool = False) -> str:
    """A day of the event in the viewer's language, or short, only its date."""
    dd, label = cfg.day_date(d), cfg.days[d]["label"]
    if not dd:
        return label
    if lang() == "ko":
        return f"{dd.month}/{dd.day}" if short else f"{label} · {dd.month}월 {dd.day}일 ({'월화수목금토일'[dd.weekday()]})"
    return f"{dd:%d %b}" if short else f"{label} · {dd:%a %d %b}"


def summary_payload(cfg, startups, hosts, r) -> dict:
    hcol = host_colors(hosts)
    days = [{"title": day_text(cfg, d), "short": day_text(cfg, d, True), "date": str(cfg.day_date(d) or "")}
            for d in range(len(cfg.days))]
    meetings, missed = [[{"id": f"{m['startup']}|{m['host']}", "day": m["day"], "start": m["start"], "end": m["end"],
                          "startup": m["startup"], "host": m["host"], "table": m["table"]} for m in ms]
                        for ms in (r["meetings"], missed_meetings(r.get("parked"), ss().statuses))]
    polish = [{"id": p.pid, "day": p.day, "start": p.start, "end": p.end, "startup": p.startup, "n": p.n,
               "note": ss().get("pol_notes", {}).get(p.pid, "")} for p in [Polish(**x) for x in r.get("polish", [])]]
    tz_short = (cfg.tz or "").split("/")[-1].replace("_", " ")
    sts = {k: v for k, v in ss().statuses.items() if v in STATUSES}
    version = hashlib.sha1(json.dumps([sts, meetings, missed, polish], sort_keys=True, default=str).encode()).hexdigest()[:16]
    return {
        "version": version, "lang": lang(), "tz": cfg.tz, "tzShort": tz_short, "days": days,
        "startups": [{"name": x.name, "priority": x.priority, "presenter": x.presenter, "days": sorted(x.days)}
                     for x in startups],
        "hosts": [{"name": h.name, "contact": h.contact, "kind": h.kind, "color": hcol[h.name], "days": sorted(h.days),
                   "only": h.only_text, "prefer": h.prefer_text} for h in hosts],
        "meetings": meetings, "missed": missed, "polish": polish, "statuses": sts, "tables": cfg.tables,
        "contacts": meeting_contacts(startups, hosts), "ro": viewer(),
    }


def apply_summary(r, val) -> bool:
    """Status changes made on the summary dashboard."""
    if viewer() or not isinstance(val, dict) or not val.get("version") or val["version"] in r.get("sum_applied", []):
        return False
    r.setdefault("sum_applied", []).append(val["version"])
    for k, v in (val.get("set") or {}).items():
        if v in STATUSES:
            ss().statuses[k] = v
        else:
            ss().statuses.pop(k, None)
    r["version"] = f"py-{int(_time.time() * 1000)}"     # the board picks up the new statuses
    return True


def summary_tab():
    s = ss()
    r = s.result
    if not r or not r.get("meetings"):
        with ui.card("no_sum"):
            ui.empty(T("gen_first"), T("gen_first_d"))
        return
    cfg = EventConfig(**r["cfg"])
    startups, _ = parse_parties(r["s_df"], "startup", cfg.labels)
    hosts, _ = parse_parties(r["h_df"], "host", cfg.labels)
    key = f"sum_{r['id']}"
    if apply_summary(r, s.get(key)):
        st.rerun()
    with st.container(key="wide_summary"):
        SUMMARY(data=summary_payload(cfg, startups, hosts, r), key=key, default=None)


I18N_KEYS = set(__import__("i18n").S)


def ko_headers(df: pd.DataFrame) -> pd.DataFrame:
    if lang() != "ko":
        return df
    def h(c):
        if c in SUMMARY_KO:
            return SUMMARY_KO[c]
        if c.endswith(" Partners"):
            return c[:-9] + " 파트너"
        return c
    return df.rename(columns=h)


def cb_lang():
    """The Language menu: always labelled in English, so anyone can find it."""
    pick = ss().get("lang_menu")
    if pick in LANGS:
        ss().lang = pick
        st.query_params["lang"] = pick


def box(k: str) -> dict:
    """Key and callback of a settings box. The event's value stays under its own name and the box only shows it:
    Streamlit forgets what a box held once its page is left, and then answers with an older value, so a value that
    is saved must not live in the box. Pressing or typing writes it back."""
    ss()[f"box_{k}"] = ss()[k]
    return {"key": f"box_{k}", "on_change": cb_box, "args": (k,)}


def cb_box(k: str) -> None:
    ss()[k] = ss()[f"box_{k}"]


def cb_gap():
    """One gap field in minutes (0.5 steps) kept in the two values the schedule uses."""
    v = max(0.0, float(ss().get("gap_f") or 0))
    ss().buffer_m, ss().buffer_s = int(v), int(round((v - int(v)) * 60))


def n_named(df: pd.DataFrame) -> int:
    """How many of a list have a name, readable or not."""
    return int((df["Name"].fillna("").astype(str).str.strip() != "").sum())


def people_table(role: str) -> None:
    """The startups or the partners of this event: bring them in, then edit them in the table."""
    s, startup = ss(), role == "startup"
    base, df = ("s_base", "s_df") if startup else ("h_base", "h_df")
    top = st.container(horizontal=True, horizontal_alignment="distribute", vertical_alignment="bottom")
    ui.section(T("startups" if startup else "hosts"), count=n_named(s[df]), where=top)
    acts = top.container(horizontal=True, vertical_alignment="center", width="content")
    if not viewer():
        dir_pick_popover(role, acts)
    with acts.popover("", icon=":material/more_horiz:", help=T("ws_more"), key=f"dots_{role}"):
        ui.head(T("template"), T("template_cap"))
        st.download_button(T("template_s" if startup else "template_h"),
                           sample_frames()[1 if startup else 2].to_csv(index=False).encode("utf-8-sig"),
                           "startups_template.csv" if startup else "hosts_template.csv", "text/csv", on_click="ignore")
        if not viewer():
            ui.head(T("rename"), T("rename_cap"))
            for c in STARTUP_COLS if startup else HOST_COLS:
                st.text_input(default_label(role, c), **box(f"lbl_{role}_{c}"), placeholder=default_label(role, c))
    if not viewer():
        with ui.card(f"folds_{role}"):
            paste_box(role)
    C = st.column_config
    s[df] = st.data_editor(
        s[base], key=f"{'s' if startup else 'h'}_{s.ver}", num_rows="dynamic", hide_index=True, placeholder="",
        column_config=labelled(role, {
            "Name": C.TextColumn(required=True, width="medium"),
            "Domain": C.TextColumn(help=T("h_domain")),
            "Days": C.TextColumn(help=T("h_days_s")),
            "Available From": C.TextColumn(help=T("h_from"), validate=TIME_VALID),
            "Available Until": C.TextColumn(help=T("h_until"), validate=TIME_VALID),
            "Blocked Times": C.TextColumn(help=T("h_blocked"), width="medium"),
            "Priority": C.CheckboxColumn(help=T("h_priority")),
            "Presenter": C.TextColumn(help=T("h_presenter")),
            "Pitch Polishing": C.CheckboxColumn(default=True, help=T("h_polish")),
            "Max Meetings": C.NumberColumn(min_value=0, step=1, format="%d", help=T("h_max")),
        } if startup else {
            "Name": C.TextColumn(required=True, width="medium"),
            "Contact": C.TextColumn(help=T("h_contact")),
            "Type": C.SelectboxColumn(options=HOST_TYPES, default="Investor"),
            "Days": C.TextColumn(help=T("h_days_h")),
            "Available From": C.TextColumn(help=T("h_from"), validate=TIME_VALID),
            "Available Until": C.TextColumn(help=T("h_until"), validate=TIME_VALID),
            "Blocked Times": C.TextColumn(help=T("h_blocked"), width="medium"),
            "Only Domains": C.TextColumn(help=T("h_only"), width="medium"),
            "Preferred Domains": C.TextColumn(help=T("h_prefer"), width="medium"),
            "Excluded Domains": C.TextColumn(help=T("h_excluded"), width="medium"),
            "Max Meetings": C.NumberColumn(min_value=0, step=1, format="%d"),
        }))


def setup_tab():
    s, top = ss(), st.container()
    with ui.card("ev"):
        ui.head(T("event"))
        n1, n2 = st.columns([2, 1], gap="medium")
        n1.text_input(T("event_name"), **box("ev_name"))
        n2.selectbox(T("tz"), TIMEZONES, **box("tz"), help=T("tz_help"), format_func=lambda z: TZ_HINT.get(z, z))
        c1, c2 = st.columns([1, 2], gap="medium")
        with c1:
            s.days_df = st.data_editor(
                s.days_base, key=f"days_{s.ver}", num_rows="dynamic", hide_index=True, width="stretch",
                column_config={"Label": st.column_config.TextColumn(T("col_day"), required=True, width="small"),
                               "Date": st.column_config.DateColumn(T("col_date"), format="YYYY-MM-DD" if lang() == "ko" else "ddd D MMM YYYY",
                                                                   help=T("date_help"))})
        with c2:
            a, b, c, d = st.columns(4)
            a.time_input(T("day_starts"), **box("t_start"), step=timedelta(minutes=5))
            b.time_input(T("day_ends"), **box("t_end"), step=timedelta(minutes=5))
            c.number_input(T("meeting_len"), 5, 180, step=1, **box("interval"))
            s.gap_f = float(int(s.get("buffer_m") or 0) + int(s.get("buffer_s") or 0) / 60)
            d.number_input(T("gap_min"), 0.0, 60.0, step=0.5, format="%g", key="gap_f",
                           help=T("gap_help"), on_change=cb_gap)
            e, f, g, h = st.columns(4, vertical_alignment="bottom")
            e.number_input(T("tables"), 1, 200, step=1, **box("tables"), help=T("tables_help"))
            f.toggle(T("lunch"), **box("lunch_on"))
            g.time_input(T("lunch_from"), **box("t_lunch_s"), step=timedelta(minutes=5), disabled=not s.lunch_on)
            h.time_input(T("lunch_until"), **box("t_lunch_e"), step=timedelta(minutes=5), disabled=not s.lunch_on)

            cfg = current_cfg()
            slots = build_slots(cfg)
            if slots:
                first = [x for x in slots if x.day == 0]
                st.caption(T("slots_caption", per=len(first), days=len(cfg.days), tables=cfg.tables, n=len(slots) * cfg.tables,
                             first=fmt(first[0].start), last=fmt(first[-1].start)))
            else:
                st.warning(T("no_slot"))
            dates = [x["date"] for x in cfg.days if x["date"]]
            if len(set(dates)) < len(dates):
                st.warning(T("days_twice"))

    with ui.card("folds_sess"):       # what most events leave as it is waits in a fold, with what is set in its line
        s.pol_days = [x for x in s.get("pol_days", []) if x in cfg.labels]
        on = s.pol_on and s.pol_days
        with st.expander(T("sess_pol") + (f" ({T('pol_set', x=', '.join(s.pol_days))})" if on else ""), key="sess_fold"):
            c1, c2 = st.columns([1, 1.6], gap="medium", vertical_alignment="top")
            with c1:
                st.text_input(T("sessions"), **box("sessions_txt"), help=T("sessions_help"))
                if not s.get("sess_err"):
                    st.caption(" · ".join(f"{x['name']} {fmt(x['start'])}–{fmt(x['end'])}" for x in cfg.session_list()))
            with c2:
                a, b, c, d = st.columns([1.4, 1, 1, 0.9])
                a.multiselect(T("pol_days"), cfg.labels, **box("pol_days"), disabled=not s.pol_on, placeholder=T("pick"))
                b.time_input(T("from"), **box("t_pol_s"), step=timedelta(minutes=5), disabled=not s.pol_on)
                c.time_input(T("until"), **box("t_pol_e"), step=timedelta(minutes=5), disabled=not s.pol_on)
                d.number_input(T("coaches"), 1, 20, **box("pol_cap"), disabled=not s.pol_on, help=T("coaches_help"))
                st.toggle(T("pol_on"), **box("pol_on"), help=T("pol_help"))
            ui.head(T("colnames"), T("colnames_cap"))
            cols_ = st.columns(len(DEFAULT_NAMES))
            for c_, k_ in zip(cols_, DEFAULT_NAMES):
                c_.text_input(T(f"nm_{k_}"), **box(f"nm_{k_}"))
        if s.get("sess_err"):
            st.error(s.sess_err)

    people_table("startup")
    people_table("host")
    with top:       # last, for what was just typed into the tables
        next_step(current_cfg())


def settled(r: dict, cfg: EventConfig, slots: list[Slot]) -> dict:
    """What of the schedule so far a new one must not touch, as solve_schedule() takes it: meetings that have begun or carry
    a mark, the ones pinned by hand, the rounds that have begun, and pairs taken off the board because somebody was
    missing. A round counts as begun only while the event is on: a rehearsal with old dates can still be planned."""
    now, sts = now_for(cfg), ss().statuses
    begun = {z.k for z in slots if auto_status(z.day, z.start, z.end, cfg, now) != "Scheduled"}
    if len(begun) == len(slots):
        begun = set()
    past = {(z.day, z.start) for z in slots if z.k in begun}
    ms = [Meeting(**m) for m in r["meetings"]]
    stay = [m for m in ms if (m.day, m.start) in past or sts.get(m.mid) in LOCK_STATUSES]
    kept = {m.mid for m in stay}
    ps = [Polish(**p) for p in r.get("polish", [])]
    ps_stay = [p for p in ps if (p.day, p.start) in past or sts.get(p.pid) in LOCK_STATUSES]
    missed = {Meeting(**m).mid for m in missed_meetings(r.get("parked"), sts)}
    return {"stay": stay, "pinned": [m for m in ms if m.lock and m.mid not in kept], "polish_stay": ps_stay, "closed": begun,
            "never": missed}


def catch_up() -> None:
    """What was typed here is saved and what others changed is here: before the whole schedule is made again."""
    S, eid = store(), ss().get("event_id")
    if S and eid:
        autosave()
        if S.head(eid)["version"] > ss().ev_version or S.items(eid, ss().get("items_t", 0.0)):
            open_event(eid)


def make_schedule(cfg, slots, startups, hosts, last: bool) -> bool | None:
    """A new schedule in place of the one so far, which stays at hand to go back to. False when nothing can be planned,
    None when somebody changed the event meanwhile, for example on the floor: then it is worth another try (not `last`)."""
    s, r = ss(), ss().result if ss().result and ss().result.get("meetings") else None
    keep = settled(r, cfg, slots) if r else {}
    old = [Meeting(**m) for m in r["meetings"]] if r else []
    same = s.redo == "keep"
    res = solve_schedule(cfg, slots, startups, hosts, s.packing_mode, s.more / 100, **keep, old=old if same else (),
                         polish_old=[Polish(**p) for p in r.get("polish", [])] if r and same else ())
    if not res.meetings:
        return False
    S = store()
    if not last and S and s.get("event_id") and S.head(s.event_id)["version"] > s.ev_version:
        return None
    was, now = ({(m.mid, m.day, m.start) for m in ms} for ms in (old, res.meetings))
    moved = {x[0] for x in was ^ now}
    fresh = {x[0] for x in now - was}      # a mark from an earlier try does not belong to a meeting at a new time
    s.before = {"event": s.get("event_id"), "result": r, "marks": {k: {i: v for i, v in held.items() if i in fresh}
                                                                    for k, held in marks().items() if k != "note"}} if r else None
    for k, held in marks().items():
        for i in fresh if k != "note" else ():
            held.pop(i, None)
    s.result = {
        "id": int(_time.time() * 1000), "meetings": [asdict(m) for m in res.meetings],
        "polish": [asdict(p) for p in res.polish],
        "parked": [m for m in r.get("parked", []) if f"{m['startup']}|{m['host']}" in keep["never"]] if r else [],
        "born": int(_time.time()), "cfg": asdict(cfg), "s_df": s.s_df.copy(), "h_df": s.h_df.copy(),
        "packing": s.packing_mode, "status": "OPTIMAL" if res.sure else "FEASIBLE", "hash": frames_hash(cfg, s.s_df, s.h_df),
        "issues": validate(cfg, slots, startups, hosts, res.meetings, s.packing_mode, res.polish),
    }
    s.made = {"of": (s.get("event_id"), s.result["born"]), "n": len(res.meetings), "polish": len(res.polish), "again": bool(r),
              "same": len(now & was), "who": [sorted({i.split("|", 1)[x] for i in moved}) for x in (0, 1)],
              "dropped": [f"{m.startup} · {m.host} ({day_text(cfg, min(m.day, len(cfg.days) - 1), True)} {fmt(m.start)})" for m in res.dropped]}
    return True


def cb_generate():
    ss().go = 3


def cb_schedule_back():
    """The schedule before the last new one, or that new one again."""
    s = ss()
    back, s.result["id"] = s.before, int(_time.time() * 1000)
    s.before = {"event": back["event"], "result": s.result, "marks": {}, "undone": not back.get("undone")}
    s.result = {**back["result"], "id": int(_time.time() * 1000) + 1, "version": f"py-back-{int(_time.time() * 1000)}"}
    for k, held in back["marks"].items():
        marks()[k].update(held)
    s.flash = ("success", T("gen_redone" if back.get("undone") else "gen_undone"))


def cb_tab(tab: str):
    """Open another tab of the event: the tabs are drawn anew with it in front."""
    ss().tab_first, ss().tab_n = tab, ss().get("tab_n", 0) + 1


def cb_summary(eid: str):
    """From a program to the meetings its numbers count."""
    if store() and ss().get("event_id") != eid:
        open_event(eid)
    cb_tab("tab4")
    ss()["_to"] = "matching"


def cb_floor(eid: str):
    """The on-site screen of a shared event."""
    if store() and ss().get("event_id") != eid:
        open_event(eid)
    ss()["_to"] = "onsite"


def cb_drill():
    """The on-site screen with its practice running."""
    ss()["_to"], ss()["_drill"] = "onsite", uuid.uuid4().hex


def cb_take_all(role: str):
    kind = "startup" if role == "startup" else "partner"
    ss()[f"dimp_{role}"] = [dir_display_name(kind, r) for r in ss().dir_df[kind].to_dict("records")]
    cb_dir_to_event(role, "add")


def event_begun(cfg: EventConfig) -> bool:
    days = [d for d in (cfg.day_date(i) for i in range(len(cfg.days))) if d]
    return bool(days) and min(days) <= now_for(cfg).date()


def next_step(cfg: EventConfig):
    """The way to the event day in four steps, with a button for the one that is next. Gone once the day is here."""
    s = ss()
    dir_pull()
    n_s, n_h = n_named(s.s_df), n_named(s.h_df)
    at = 0 if not n_s else 1 if not n_h else 2 if not (s.result and s.result.get("meetings")) else 3
    bad = sum(len(parse_parties(df, role, cfg.labels)[1]) for df, role in ((s.s_df, "startup"), (s.h_df, "host"))) if at == 2 else 0
    if viewer() or (at == 3 and (event_begun(cfg) or s.get("_drill"))):
        return
    names = [f"{T('startups')} {n_s or ''}", f"{T('hosts')} {n_h or ''}", T("tab2_short"), T("drill")]
    with ui.card("next"):
        row = st.container(horizontal=True, horizontal_alignment="distribute", vertical_alignment="center")
        row.html('<div class="u-steps">' + "".join(ui.dot(n, "green" if i < at else "blue" if i == at else "") for i, n in enumerate(names))
                 + f'</div><p class="u-note">{esc(T("next_fix", n=bad) if bad else T(f"next_{at}"))}</p>')
        if at < 2 and s.dir_df["startup" if at == 0 else "partner"].empty:
            if row.button(T("dir_go"), type="primary", key="next_go"):
                st.switch_page(PAGES["companies"])
        else:
            go, args = ((cb_take_all, ("startup",)), (cb_take_all, ("host",)), (cb_tab, ("tab2",)), (cb_drill, ()))[at]
            row.button(T("next_go_fix" if bad else f"next_go_{at}"), type="primary", key="next_go", on_click=go, args=args)


def why_none(p: Party, others: list[Party], slots: list[Slot]) -> str:
    """Why somebody who comes has no meeting."""
    if not any(p.available(z) for z in slots):
        return T("why_time")
    fits = any(compatible(p, x) if p.role == "startup" else compatible(x, p) for x in others)
    return T("why_full" if fits else "why_rules")


def outdated(r: dict) -> bool:
    """The settings or the lists have changed since the schedule was made."""
    s = ss()
    return bool(r.get("hash")) and r["hash"] != frames_hash(current_cfg(), s.s_df, s.h_df)


def schedule_card(r: dict, slots: list[Slot], coming: list[Party], there: list[Party], cfg: EventConfig) -> None:
    """What the schedule gives everybody and, after a press, what it changed and the way back."""
    s = ss()
    made = s.made if s.get("made") and s.made["of"] == (s.get("event_id"), r.get("born")) else {}   # also after a look at another page
    n_of = Counter(m[f] for m in r["meetings"] for f in ("startup", "host"))

    def span(ps: list[Party]) -> str:
        ns = [n_of[p.name] for p in ps]
        return T("gen_range", a=min(ns), b=max(ns)) if min(ns) != max(ns) else T("gen_one", a=ns[0])
    pri, rest = [x for x in coming if x.priority], [x for x in coming if not x.priority]
    with ui.card("plan"):
        if made:
            how = T("gen_same") if made["again"] and not any(made["who"]) else \
                T("gen_diff", same=made["same"], s=len(made["who"][0]), h=len(made["who"][1])) if made["again"] else \
                T("gen_pol", n=made["polish"]) if made["polish"] else ""
            st.html(f'<div class="u-ok">{ui.dot(T("gen_done", n=made["n"]), "green")}<p>{esc(how)}</p></div>')
            if made["dropped"]:
                st.warning(T("dropped") + md_safe(", ".join(made["dropped"])))
        else:
            ui.head(T("gen_now"))
        facts = [(T("m_meetings"), str(len(r["meetings"])))] if not made else []
        if coming:
            facts.append((T("gen_per_s"), " · ".join(([span(rest)] if rest else []) + ([T("gen_pri", r=span(pri))] if pri else []))))
        if there:
            facts.append((T("gen_per_h"), span(there)))
        was = EventConfig(**r["cfg"])   # the tables and rounds it was made for
        facts.append((T("gen_free"), f"{max(0, len(build_slots(was)) * was.tables - len(r['meetings'])):,}"))
        none = [f"{p.name} ({why_none(p, others, slots)})" for ps, others in ((coming, there), (there, coming)) for p in ps if not n_of[p.name]]
        if none:
            facts.append((T("gen_without"), ", ".join(none)))
        ui.facts(facts)
        row = st.container(horizontal=True, vertical_alignment="center", gap="small")
        row.button(T("gen_board"), on_click=cb_tab, args=("tab3",), key="plan_board")
        back = s.get("before")
        if back and back["event"] == s.get("event_id") and not viewer():
            row.button(T("gen_redo" if back.get("undone") else "gen_undo"), type="tertiary", on_click=cb_schedule_back, key="plan_back")
        if not viewer() and not event_begun(cfg):
            row.button(T("next_go_3"), type="tertiary", on_click=cb_drill, key="plan_drill")
        if made and made["again"] and any(made["who"]):
            with st.expander(T("gen_who")):
                ui.facts([(T(k), ", ".join(names)) for k, names in zip(("startups", "hosts"), made["who"]) if names])


def generate_tab():
    s, cfg = ss(), current_cfg()
    slots = build_slots(cfg)
    startups, e1 = parse_parties(s.s_df, "startup", cfg.labels)
    hosts, e2 = parse_parties(s.h_df, "host", cfg.labels)
    errors, coming, there = e1 + e2, [x for x in startups if not x.absent], [h for h in hosts if not h.absent]
    r = s.result if s.result and s.result.get("meetings") else None

    def away(all_: list, here: list) -> str:
        return T("not_here", n=len(all_) - len(here)) if len(all_) > len(here) else ""
    seats = len(slots) * cfg.tables
    ui.stats([(T("m_attending"), len(coming), away(startups, coming)), (T("m_hosts"), len(there), away(hosts, there)),
              (T("m_seats"), f"{seats:,}", T("m_seats_d", tables=cfg.tables, n=len(slots)))])
    if errors:
        st.error(T("fix_errors") + "\n\n" + "\n".join(f"- {md_safe(e)}" for e in errors))
    for h in there:
        if h.only and not any(compatible(a, h) for a in coming):
            st.warning(T("only_none", h=h.name, tags=h.only_text))

    s.setdefault("redo", "keep")
    s.setdefault("more", 20)
    if s.get("packing_mode") not in PACKING:
        s.packing_mode = "block"
    if not viewer():
        with ui.card("make"):
            ui.head(T("generate"), T("always"))
            if r:
                st.radio(T("generate_again"), ["keep", "new"], format_func=lambda k: T("redo_" + k), **box("redo"),
                         captions=[T("redo_keep_d"), T("redo_new_d")], label_visibility="collapsed")
                keep = settled(r, cfg, slots)
                if keep["stay"] or keep["pinned"]:
                    st.caption(T("redo_stay", n=len(keep["stay"]) + len(keep["pinned"])))
            row = st.container(horizontal=True, vertical_alignment="center", gap="medium")
            ready = coming and there and slots and not errors
            row.button(T("generate_again" if r else "generate"), type="primary", disabled=not ready, on_click=cb_generate, key="make_go")
            busy = row.empty()
            if not coming or not there:
                busy.caption(T("gen_need"))
            elif r and outdated(r):
                busy.html(ui.dot(T("setup_changed"), "orange"))
            with st.expander(T("more_settings")):
                a, b = st.columns([1.3, 1], gap="large")
                a.radio(T("packing"), PACKING, format_func=lambda k: T("pack_" + k), **box("packing_mode"),
                        captions=[T(f"pack_{k}_d") for k in PACKING])
                b.radio(T("more"), MORE, format_func=lambda n: T("more_n", n=n) if n else T("more_0"), **box("more"))
                peak = max((sum(h.available(z) for h in there) for z in slots), default=0)
                if s.packing_mode == "front" and peak > cfg.tables:
                    st.warning(T("warn_front", peak=peak, tables=cfg.tables))
            tries = s.pop("go", 0)
            if tries and ready:
                with busy.container(), st.spinner(T("spinner")):
                    done = make_schedule(cfg, slots, startups, hosts, tries == 1)
                if done is None:
                    s.go = tries - 1
                    st.rerun()
                if done:
                    first, r = not r, s.result
                    autosave()
                    if first:       # the button and the first steps above speak of a schedule now
                        st.rerun()
                else:
                    st.error(T("gen_none"))
    if r:
        schedule_card(r, slots, coming, there, cfg)
    elif viewer():
        with ui.card("no_plan"):
            ui.empty(T("gen_first"), T("gen_view"))


def results_tab():
    s = ss()
    r = s.result
    if not r or not r.get("meetings"):
        with ui.card("no_board"):
            ui.empty(T("gen_first"), T("gen_first_d"))
        return
    cfg = EventConfig(**r["cfg"])
    slots = build_slots(cfg)
    startups, _ = parse_parties(r["s_df"], "startup", cfg.labels)
    hosts, _ = parse_parties(r["h_df"], "host", cfg.labels)
    now = now_for(cfg)

    bar = st.container(key="wide_days", horizontal=True, horizontal_alignment="distribute", vertical_alignment="center")
    if s.get("day_sel") not in range(len(cfg.days)):
        s.day_sel = 0
    day = bar.segmented_control(T("day"), list(range(len(cfg.days))), format_func=lambda d: day_text(cfg, d), key="day_sel",
                                label_visibility="collapsed", required=True) or 0
    acts = bar.container(horizontal=True, vertical_alignment="center", width="content", gap="medium")
    with acts.popover(T("how_board"), type="tertiary"):
        st.markdown(T("board_cap"))
    files = acts.popover(T("dl_menu"))   # filled last: the workbook takes a moment and the board must not wait
    key = f"board_{r['id']}_{day}"
    apply_board(r, cfg, slots, startups, hosts, day, s.get(key))

    meetings = [Meeting(**m) for m in r["meetings"]]
    polish = [Polish(**p) for p in r.get("polish", [])]
    missed = [Meeting(**m) for m in missed_meetings(r.get("parked"), s.statuses)]
    parked = len(r.get("parked", [])) - len(missed)      # what still needs a seat

    if outdated(r):
        st.warning(T("setup_changed"))
    hard, soft = ([text for kind, text in r.get("issues", []) if (kind == "clash") == bad] for bad in (True, False))

    counts = defaultdict(int)
    for m in meetings:
        counts[m.startup] += 1
    att = [x for x in startups if not x.absent]
    data = board_payload(day, cfg, slots, startups, hosts, r)
    board_seen(r, day, data["version"])
    with st.container(key="wide_board"):
        BOARD(data=data, key=key, default=None)

    ui.stats([(T("m_meetings"), len(meetings), T("unplaced", n=parked) if parked else ""),
              (T("m_with"), f"{sum(1 for x in att if counts[x.name])}/{len(att)}"),
              (T("m_avg"), f"{len(meetings) / max(1, len(att)):.1f}"),
              (T("m_pol"), len(polish) if polish else T("off")), (T("m_clash"), len(hard))])
    if hard:
        with ui.card("folds_clash").expander(T("clashes_exp", n=len(hard)), expanded=False):
            st.markdown("\n".join(f"- {i}" for i in hard[:40]))
    elif not parked:
        st.html(f'<div class="u-ok">{ui.dot(T("verified"), "green")}<p>{esc(T("verified_cap"))}</p></div>')
    if soft:
        st.caption(T("gaps_note", n=len(soft)))

    day_pol = sorted([p for p in polish if p.day == day], key=lambda p: (p.k, p.startup))
    if day_pol or day in cfg.pol_days:
        ui.section(T("practice"), T("practice_cap"))
        P_ = {x.name: x for x in startups}
        pdf = pd.DataFrame([{
            "Time": f"{fmt(p.start)}–{fmt(p.end)}", "Startup": p.startup,
            "Presenter": P_[p.startup].presenter if p.startup in P_ else "",
            "Round": T("round_1") if p.n == 1 else T("round_2") if p.n == 2 else T("round_n", n=p.n),
            "Status": s.statuses.get(p.pid, "Auto"),
            "Focus / Mentor Note": s.pol_notes.get(p.pid, ""),
        } for p in day_pol], columns=["Time", "Startup", "Presenter", "Round", "Status", "Focus / Mentor Note"])
        pkey = f"pp_{r['id']}_{day}_{r.get('version', '')}"
        st.data_editor(pdf, key=pkey, hide_index=True, disabled=["Time", "Startup", "Presenter", "Round"],
                       on_change=cb_practice_edit, args=(pkey, [p.pid for p in day_pol]),
                       column_config={
                           "Time": st.column_config.TextColumn(T("pc_time")),
                           "Startup": st.column_config.TextColumn(T("pc_startup")),
                           "Round": st.column_config.TextColumn(T("pc_round")),
                           "Status": st.column_config.SelectboxColumn(
                               T("pc_status"), options=STATUS_CHOICES, required=True, help=T("auto_help"),
                               format_func=lambda o: T("st_auto") if o == "Auto" else st_label(o)),
                           "Presenter": st.column_config.TextColumn(T("pc_presenter"), help=T("presenter_help")),
                           "Focus / Mentor Note": st.column_config.TextColumn(T("pc_note"), width="large")})

    stamp = now.strftime("%Y%m%d_%H%M")
    with files:
        ui.head(T("dl_excel"), T("excel_lang") if lang() == "ko" else "")
        st.download_button(T("dl_go"),
                           build_excel(cfg, slots, startups, hosts, meetings, s.statuses, now, polish,
                                       s.get("pol_notes", {}), missed),
                           f"matching_schedule_{stamp}.xlsx",
                           "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", type="primary", on_click="ignore", key="dl_xlsx")
        ui.head(T("dl_csv"))
        st.download_button(T("dl_go"),
                           meetings_table(cfg, sorted([*meetings, *missed], key=lambda m: (m.day, m.start, m.table)), s.statuses, now,
                                          hosts).to_csv(index=False).encode("utf-8-sig"),
                           f"meetings_{stamp}.csv", "text/csv", on_click="ignore", key="dl_csv")


# --------------------------------------------------------------------------------------
# Company directory: the team's master list of startups and partners. Events pull from it.
# --------------------------------------------------------------------------------------
DIR_FIELDS = {k: company.fields(k) for k in ("startup", "partner")}   # column order of tables and saved rows
DIR_NAME = {"startup": "Company (EN)", "partner": "Organisation"}
ST_KO = {"Scheduled": "예정", "Ongoing": "진행 중", "Done": "완료", "No-Show": "노쇼"}


def st_label(x: str) -> str:
    return ST_KO.get(x, x) if lang() == "ko" else x
PAGES: dict = {}
DIR_HELP = {"Company (EN)": "dir_h_name_en", "Tags": "dir_h_tags", "Presenter": "dir_h_presenter",
            "Prefers": "h_prefer", "Only meets": "h_only", "Excludes": "h_excluded", "Type": "dir_h_type",
            "Stage": "dir_h_stage"}
DIR_ALIASES = {  # field -> words that identify its header (Korean and English). The match that ends furthest
    # right in the header wins ('담당자 이메일' is an email), then the longer word ('대표자 영문' over '영문').
    "startup": [
        ("CEO (EN)", ("대표자 영문", "대표 영문", "대표자명 (영문)", "ceo (en)", "ceo en", "ceo english", "representative (en)")),
        ("Company (EN)", ("영문", "english", "company (en)", "company name", "startup name", "startup", "company", "name",
                          "영문명", "영문 회사명", "영문 기업명")),
        ("Company (KR)", ("국문", "회사명 (국문)", "기업명", "회사명", "한글", "국문명", "한글명", "스타트업명", "기업 이름",
                          "회사 이름", "스타트업 이름", "업체명", "참가기업", "참가 기업")),
        ("CEO", ("대표", "ceo", "founder", "representative", "대표자", "대표자명")),
        ("Email", ("mail", "메일", "이메일", "email", "e-mail")),
        ("Phone", ("phone", "전화", "연락처", "mobile", "휴대", "tel", "휴대폰", "핸드폰", "휴대전화")),
        ("Website", ("website", "홈페이지", "웹사이트", "url", "web", "사이트")),
        ("Tags", ("tag", "domain", "sector", "industry", "분야", "업종", "카테고리", "category", "산업", "태그")),
        ("One-liner", ("one-liner", "one liner", "한줄", "한 줄", "소개", "summary", "슬로건", "tagline",
                       "short description", "한 줄 설명", "한줄 설명", "짧은 설명", "한 줄 요약", "한줄 요약")),
        ("Description", ("회사 소개", "회사소개", "기업 소개", "기업소개", "사업 소개", "사업소개", "상세 소개", "about",
                         "overview", "description", "company description", "long description", "사업 내용", "사업내용",
                         "설명", "기업 설명", "회사 설명", "사업 설명", "소개글", "기업 개요", "회사 개요", "business description",
                         "startup description", "about us", "company overview", "기업소개서", "what problem",
                         "problem do you solve", "어떤 문제", "문제를 어떻게", "해결하나요")),
        ("Product", ("제품", "서비스", "product", "service", "솔루션", "solution", "아이템", "주요 제품", "서비스 소개",
                     "제품 소개", "아이템 소개", "솔루션 소개")),
        ("Revenue", ("매출", "revenue", "sales", "turnover", "매출액")),
        ("Global", ("해외", "global", "overseas", "export", "수출", "진출", "해외 진출")),
        ("IP", ("특허", "인증", "patent", "certif", "지식재산", "지재권")),
        ("Founded", ("found", "설립", "창업일", "established")),
        ("Stage", ("stage", "단계", "round", "라운드", "투자 단계", "투자단계")),
        ("Raised", ("누적 투자", "누적투자", "total raised", "raised", "funding", "총 투자", "투자금", "투자 금액", "투자금액",
                    "총투자")),
        ("Last round", ("최근 투자", "최근투자", "last round", "latest round", "직전 투자", "recent funding", "last funding")),
        ("Investors", ("투자사", "투자자", "investor", "vc", "주요 투자", "투자 기관")),
        ("Raising", ("유치 계획", "투자 계획", "raising", "fundraising plan", "target raise", "희망 투자", "목표 투자",
                     "투자 유치 희망", "투자유치계획", "fundraising")),
        ("Employees", ("employee", "직원", "인원", "headcount", "임직원", "팀 규모")),
        ("Location", ("소재지", "주소", "address", "location", "지역", "hq", "headquarter", "본사", "city")),
        ("Biz No.", ("사업자", "business registration", "biz no", "brn", "registration number", "사업자번호")),
        ("Contact", ("담당자", "contact person", "contact", "manager", "실무자", "담당")),
        ("Presenter", ("present", "발표", "피칭", "attendee", "참석")),
        ("Booth", ("booth", "부스")),
        ("Deck", ("deck", "ir", "소개서", "자료", "ir 자료", "pitch deck", "피치덱")),
        ("Notes", ("note", "메모", "비고", "remark", "기타")),
    ],
    "partner": [
        ("Only meets", ("only", "전용", "만 만남", "이 분야만")),
        ("Excludes", ("exclud", "제외", "avoid")),
        ("Prefers", ("prefer", "interest", "관심", "선호", "focus", "thesis")),
        ("Organisation", ("organi", "기관", "회사", "company", "investor", "firm", "partner", "corporate", "기관명", "회사명",
                          "company name", "investor name", "organisation name", "organization name", "firm name")),
        ("Title", ("title", "직함", "직책", "position", "role", "직위")),
        ("Contact", ("contact", "담당", "이름", "name", "person", "담당자")),
        ("Email", ("mail", "메일", "이메일")),
        ("Phone", ("phone", "전화", "연락처", "mobile", "휴대", "tel")),
        ("Type", ("type", "유형", "구분", "kind")),
        ("Country", ("country", "국가", "region", "지역")),
        ("Website", ("website", "홈페이지", "웹사이트", "url", "web")),
        ("Notes", ("note", "메모", "비고", "remark", "기타")),
    ],
}


def dir_cols(kind: str) -> list[str]:
    extra = (ss().get("dir_extra") or {}).get(kind, [])
    return DIR_FIELDS[kind] + [c for c in extra if c not in DIR_FIELDS[kind]]


def dir_label(col: str) -> str:
    return DIR_LABELS.get(lang(), {}).get(col) or DIR_LABELS["en"].get(col) or col


def dir_tidy(df: pd.DataFrame, kind: str, ver: int | None = None) -> pd.DataFrame:
    """Every column as text, blank rows dropped, a stable id on every row."""
    cols = dir_cols(kind)
    df = df.copy()
    for c in ["_id"] + cols:
        if c not in df.columns:
            df[c] = ""
    df = df[["_id"] + cols].astype(object).where(pd.notna(df[["_id"] + cols]), "")
    df = df.map(lambda v: "" if is_blank(v) else str(v).strip())
    if kind == "startup":    # '프리시드', 'seed 투자', '시리즈A' -> Pre-seed, Seed, Series A
        df["Stage"] = [company.normalize_stage(v) for v in df["Stage"]]
    keep = pd.Series([any(r[c] for c in cols) for _, r in df.iterrows()], index=df.index, dtype=bool)
    df = df[keep].reset_index(drop=True)
    tag = f"{ss().setdefault('sid', uuid.uuid4().hex[:6])}{ver if ver is not None else ss().get('dir_ver', 0)}"
    df["_id"] = [v or f"{tag}r{i}" for i, v in enumerate(df["_id"])]
    return df


def dir_set(kind: str, df: pd.DataFrame) -> None:
    ss().dir_base[kind] = ss().dir_df[kind] = dir_tidy(df, kind)
    ss().dir_ver = ss().get("dir_ver", 0) + 1


def dir_doc(kind: str) -> str:
    """The list as saved text. Kept while the table is the same object: every change makes a new table (nothing
    edits one in place), so the same object always means the same text."""
    df, extra = ss().dir_df[kind], tuple(ss().dir_extra.get(kind, []))
    memo = ss().setdefault("_dir_doc_memo", {})
    hit = memo.get(kind)
    if hit and hit[0] is df and hit[1] == extra:
        return hit[2]
    doc = json.dumps({"fields": list(extra), "rows": df.to_dict("records")}, sort_keys=True, ensure_ascii=False)
    memo[kind] = (df, extra, doc, hashlib.sha1(doc.encode()).hexdigest())
    return doc


def dir_doc_sha(kind: str) -> str:
    dir_doc(kind)
    return ss()["_dir_doc_memo"][kind][3]


def init_dir() -> None:
    s = ss()
    if "dir_base" not in s:
        s.dir_extra = {"startup": [], "partner": []}
        s.dir_base, s.dir_df = {}, {}
        s.dir_version, s.dir_saved, s.dir_basedoc = {"startup": 0, "partner": 0}, {}, {}
        for k in DIR_FIELDS:
            s.dir_base[k] = s.dir_df[k] = dir_tidy(pd.DataFrame(), k, 0)
            dir_mark_saved(k)
        s.dir_ver = 1


def dir_mark_saved(kind: str) -> None:
    """What is on screen now is what the team workspace has: the starting point for the next merge."""
    ss().dir_saved[kind] = dir_doc_sha(kind)
    ss().setdefault("dir_basedoc", {})[kind] = dir_doc(kind)


def dir_merge(base: dict, mine: dict, theirs: dict) -> tuple[dict, list[str]]:
    """Two people saved the directory at the same moment: keep both, company by company and field by field.
    A field both changed differently keeps their value (returned as 'row id|field')."""
    def as_map(d):
        return {r.get("_id"): r for r in d.get("rows") or [] if r.get("_id")}
    b, m, t = as_map(base), as_map(mine), as_map(theirs)
    rows, clash = programs.merge3(b, m, t)
    order = [r.get("_id") for r in theirs.get("rows") or []] + [r.get("_id") for r in mine.get("rows") or []]
    seen, out = set(), []
    for i in order:
        if i in rows and i not in seen:
            seen.add(i)
            out.append(rows[i])
    bf, mf, tf = (list(d.get("fields") or []) for d in (base, mine, theirs))
    fields = [f for f in tf + [x for x in mf if x not in tf] if not (f in bf and (f not in mf or f not in tf))]
    return {"fields": fields, "rows": out}, [c.replace(".", "|", 1) for c in clash]


def dir_load_doc(kind: str, doc: dict) -> None:
    ss().dir_extra[kind] = list(doc.get("fields", []))
    dir_set(kind, pd.DataFrame(doc.get("rows", [])))


def dir_pull(force: bool = False) -> None:
    """Team workspace: load the shared directory when someone else saved a newer one. Asked for many times in a
    run, done once (the store keeps reads for a few seconds anyway)."""
    S = store()
    if not S:
        return
    init_dir()
    if not force and ss().get("_pulled") == ss().get("_run"):
        return
    ss()["_pulled"] = ss().get("_run")
    if force:
        S.forget()
    ro = viewer()   # a viewer has nothing of their own to keep
    for kind in DIR_FIELDS:
        v = S.dir_version(kind)
        if v <= ss().dir_version.get(kind, 0):
            continue
        if not (force or ro) and dir_doc_sha(kind) != ss().dir_saved.get(kind):
            continue   # unsaved edits here: dir_autosave merges them onto the newer list
        row = S.get_dir(kind)
        if row:
            dir_load_doc(kind, json.loads(row["data"]))
            ss().dir_version[kind] = row["version"]
            dir_mark_saved(kind)


def dir_autosave() -> None:
    S = store()
    if not S or viewer():
        return
    for kind in DIR_FIELDS:
        clash, who = [], ""
        for _ in range(4):   # a teammate saved first: merge onto theirs and try again
            if dir_doc_sha(kind) == ss().dir_saved.get(kind):
                break
            doc = dir_doc(kind)
            v = S.save_dir(kind, doc, ss().dir_version.get(kind, 0), me())
            if v:
                ss().dir_version[kind] = v
                dir_mark_saved(kind)
                break
            row = S.get_dir(kind)
            if not row:
                break
            who = row.get("updated_by") or "?"
            theirs = json.loads(row["data"])
            base = json.loads((ss().get("dir_basedoc") or {}).get(kind) or '{"fields": [], "rows": []}')
            merged, c = dir_merge(base, json.loads(doc), theirs)
            clash += c
            ss().dir_extra[kind] = list(theirs.get("fields") or [])
            dir_load_doc(kind, theirs)                 # their version is the new starting point
            ss().dir_version[kind] = row["version"]
            dir_mark_saved(kind)
            dir_load_doc(kind, merged)                 # with our changes on top, saved on the next turn
        if who:
            if clash:
                df = ss().dir_df[kind]
                names = {r["_id"]: dir_display_name(kind, r) for r in df.to_dict("records")}
                what = ", ".join(sorted({(f"{names.get(c.split('|')[0], '?')} {dir_label(c.split('|', 1)[1])}"
                                          if "|" in c else names.get(c, "?")) for c in clash}))
                ss().flash = ("warning", T("dir_conflict", who=who, f=what))
            else:
                ss().flash = ("info", T("dir_merged_team", who=who))
            st.rerun()


def dir_commit() -> None:
    """Make the current edits the new starting point (before the filter or the view changes)."""
    for kind in DIR_FIELDS:
        ss().dir_base[kind] = ss().dir_df[kind]
    ss().dir_ver += 1


_EN = re.compile(r"영문|\b(en|eng|english)\b")
_KR = re.compile(r"국문|한글|\b(kr|kor|korean)\b")
_CONTACT_WORDS = ("mail", "메일", "phone", "전화", "연락처", "휴대", "tel", "mobile")


def _other_field(n: str) -> bool:
    """The header names something other than the company ('Description (EN)', '기업 설명 (영문)')."""
    return any(norm(w) in n for f, ws in DIR_ALIASES["startup"]
               if f not in ("Company (EN)", "Company (KR)", "CEO", "CEO (EN)") for w in ws
               if norm(w) not in ("name", "이름") and len(norm(w)) >= 2)


def guess_dir(header: str, kind: str, taken: set) -> str:
    """Which directory field a sheet's column is: its exact label, then English / Korean name markers, then the
    alias it ends with ('담당자 이메일' is an email, 'contact name' a contact)."""
    n = norm(header)
    for f in dir_cols(kind):
        if n in {norm(f), norm(dir_label(f)), norm(DIR_LABELS["ko"].get(f, f)), norm(DIR_LABELS["en"].get(f, f))} \
                and f not in taken:
            return f
    if n in {"연번", "순번", "번호", "no", "no.", "timestamp", "타임스탬프"}:
        return "(ignore)"
    if kind == "startup" and any(w in n for w in ("product stage", "제품 단계", "개발 단계", "trl", "기술 성숙")):
        return "(new)"   # how far the product is, not the funding stage
    if kind == "startup" and any(w in n for w in ("one-liner", "one liner", "한 줄", "한줄")) and _KR.search(n) \
            and "One-liner (KR)" not in taken:
        return "One-liner (KR)"   # 'One-liner in Korean', '한 줄 소개 (국문)'
    if kind == "startup" and _KR.search(n) and "Description (KR)" not in taken and \
            any(w in n for w in ("description", "소개", "설명", "overview", "about")) and \
            not any(w in n for w in ("한 줄", "한줄", "one-liner", "one liner")):
        return "Description (KR)"   # '회사 소개 (국문)', 'Description (KR)'
    # A question from a form ('English comfort of the person who will pitch at CES | ...'): only words near its
    # start say what it is about, and none of them is a company name.
    q = company.clean_header(header).split()
    question = len(q) >= 5
    if question:
        n = norm(" ".join(q[:4]))
    if kind == "startup" and not question and not any(w in n for w in _CONTACT_WORDS):
        if any(w in n for w in ("대표", "ceo", "founder", "representative")):
            f = "CEO (EN)" if _EN.search(n) else "CEO"
            if f not in taken:
                return f
        elif not _other_field(n) and _EN.search(n) and "Company (EN)" not in taken:
            return "Company (EN)"
        elif not _other_field(n) and _KR.search(n) and "Company (KR)" not in taken:
            return "Company (KR)"
    best, score = None, None
    lang_only = kind == "startup" and _other_field(n)   # '(영문)' says which language, not which field
    for i, (f, words) in enumerate(DIR_ALIASES[kind]):
        if f in taken or (question and f in ("Company (EN)", "Company (KR)", "CEO", "CEO (EN)")):
            continue
        for w in words:
            w = norm(w)
            if lang_only and w in ("영문", "국문", "한글", "english", "korean", "영문명", "국문명", "한글명"):
                continue
            at = n.rfind(w)
            if at >= 0:
                # the word that ends last names the column (Korean and English put the head noun last), but a bare
                # 'name' only counts when nothing else matches; then the longer word, then the one listed first
                sc = (w not in ("name", "이름"), at + len(w), len(w), -i)
                if score is None or sc > score:
                    best, score = f, sc
    if best:
        return best
    if n in {"", "no", "no.", "#", "번호", "순번", "순서", "연번", "index", "sheet"} or n.startswith(("unnamed", "column ")):
        return "(ignore)"
    return "(new)"     # keep everything: a column we do not know becomes its own field


def guess_name_side(field: str, values, taken: set) -> str:
    """A single name column ('스타트업명', 'Startup') goes to Korean or English by what is written in it."""
    if field not in ("Company (EN)", "Company (KR)"):
        return field
    vals = [str(v) for v in values if not is_blank(v)][:30]
    if not vals:
        return field
    hangul = sum(any("\uac00" <= ch <= "\ud7a3" for ch in v) for v in vals) / len(vals)
    other = "Company (KR)" if field == "Company (EN)" else "Company (EN)"
    want = "Company (KR)" if hangul >= 0.6 else "Company (EN)" if hangul <= 0.2 else field
    return want if want != field and other not in taken else field


SRC_MAX = 3 * 1024 * 1024   # originals larger than this are not kept (only their rows)


def keep_source(kind: str, f, book: dict) -> None:
    """Keep the uploaded file as it was, so the original can be opened again (Companies, Files)."""
    import base64
    raw = f.getvalue()
    limit = SRC_MAX if store() else 700 * 1024   # this browser's storage is small
    sheets = {n: {"cols": [str(c) for c in df.columns], "rows": df.astype(str).values.tolist()[:2000]}
              for n, df in book.items()}
    data = {"filename": f.name, "kind": kind, "size": len(raw), "sheets": sheets,
            "b64": base64.b64encode(raw).decode() if len(raw) <= limit else ""}
    try:
        programs.Docs().put("source", new_id_src(), data, 0, kind, f.name)
    except Exception:  # noqa: BLE001  (keeping a copy never blocks the import)
        pass


def new_id_src() -> str:
    return f"f{uuid.uuid4().hex[:12]}"


def cb_dir_upload(kind: str):
    f = ss().get(f"dir_up_{kind}")
    if not f:
        return
    try:
        book = read_book(f)
    except Exception as e:  # noqa: BLE001
        ss().flash = ("error", T("f_read_fail", f=f.name, e=e))
        return
    keep_source(kind, f, book)
    if len(book) == 1:
        ss().pop(f"book_dir_{kind}", None)
        ss()[f"dir_paste_{kind}"] = book_text(book, list(book))
        return
    best = load_book(f"dir_{kind}", book, kind, f"dir_paste_{kind}")
    msg = T("f_loaded_tab", f=f.name, n=len(book), s=best)
    # a second tab that clearly holds the other list is prepared on the other side too
    other = "partner" if kind == "startup" else "startup"
    cands = [n for n in book if n != best and any(w in norm(n) for w in SHEET_HINTS[other])]
    if cands and not ss().get(f"dir_paste_{other}"):
        o = load_book(f"dir_{other}", book, other, f"dir_paste_{other}")
        msg += " " + T("f_other_tab", s=o, side=T("dir_" + other + "s"))
    ss().flash = ("info", msg)


def cb_dir_import(kind: str):
    s = ss()
    df = parse_paste(s.get(f"dir_paste_{kind}", ""))
    if df is None:
        s.flash = ("error", T("f_nothing"))
        return
    out = pd.DataFrame(index=range(len(df)))
    for i, c in enumerate(df.columns):
        f = s.get(f"dmap_{kind}_{i}_{hashlib.md5(c.encode()).hexdigest()[:6]}", "(ignore)")
        if f == "(new)":
            f = company.clean_header(c)   # a long form question becomes a short field name
            if f not in dir_cols(kind):
                s.dir_extra[kind].append(f)
        if f != "(ignore)" and f not in out.columns:
            out[f] = df[c].reset_index(drop=True)
    name = DIR_NAME[kind]
    if name not in out.columns and not (kind == "startup" and "Company (KR)" in out.columns):
        s.flash = ("error", T("dir_need_name", col=dir_label(name)))
        return
    new = dir_tidy(out, kind, s.dir_ver + 1)
    old = dir_tidy(s.dir_df[kind], kind)
    if s.get(f"dir_mode_{kind}", "merge") == "merge":
        # the same company is found by its English or Korean name, ignoring (주), Co., Ltd. and the like
        cols_n = [name, "Company (KR)"] if kind == "startup" else [name]

        def keys(r):
            return [k for k in (company.name_key(r.get(c)) for c in cols_n) if k]
        idx = {}
        for i, r in old.iterrows():
            for k in keys(r):
                idx.setdefault(k, i)
        added = updated = 0
        rows = old.to_dict("records")
        for r in new.to_dict("records"):
            hit = next((idx[k] for k in keys(r) if k in idx), None)
            if hit is not None:
                cur = rows[hit]
                for c in out.columns:
                    if r.get(c):
                        cur[c] = r[c]
                updated += 1
            else:
                rows.append(r)
                for k in keys(r):
                    idx.setdefault(k, len(rows) - 1)
                added += 1
        dir_set(kind, pd.DataFrame(rows))
        s.flash = ("success", T("dir_merged", a=added, u=updated))
    else:
        dir_set(kind, new)
        s.flash = ("success", T("dir_replaced", n=len(new)))
    s[f"dir_paste_{kind}"] = ""


def dir_import_box(kind: str):
    s = ss()
    st.file_uploader(T("import_file"), type=["csv", "xlsx", "xls"], key=f"dir_up_{kind}",
                     on_change=cb_dir_upload, args=(kind,), max_upload_size=ui.MAX_UPLOAD)
    sheet_picker(f"dir_{kind}", f"dir_paste_{kind}")
    st.text_area(T("dir_paste"), key=f"dir_paste_{kind}", height=110,
                 placeholder="회사명\t영문명\t대표자\t이메일\n플렉스컷\tFlexcuit\t김민지\tmj@flexcuit.com")
    df = parse_paste(s.get(f"dir_paste_{kind}", ""))
    if df is None:
        return
    st.caption(T("rows_found", n=len(df)))
    opts = ["(ignore)", "(new)"] + dir_cols(kind)
    show = {"(ignore)": T("ignore"), "(new)": T("dir_new_field"), **{c: dir_label(c) for c in dir_cols(kind)}}
    taken, grid = set(), st.columns(min(3, len(df.columns)))
    for i, c in enumerate(df.columns):
        k = f"dmap_{kind}_{i}_{hashlib.md5(c.encode()).hexdigest()[:6]}"
        if k not in s:
            s[k] = guess_dir(c, kind, taken)
            if kind == "startup":
                s[k] = guess_name_side(s[k], df[c], taken)
        if s[k] not in ("(ignore)", "(new)"):
            taken.add(s[k])
        sample = ", ".join(str(v) for v in df[c].head(2) if not is_blank(v))[:40]
        grid[i % len(grid)].selectbox(c, opts, key=k, format_func=lambda o, show=show: show.get(o, o),
                                      help=T("eg", x=sample) if sample else None)
    st.radio("mode", ["merge", "replace"], horizontal=True, key=f"dir_mode_{kind}", label_visibility="collapsed",
             format_func=lambda o: T("dir_mode_" + o))
    st.button(T("import_n", n=len(df)), key=f"dir_go_{kind}", type="primary", on_click=cb_dir_import, args=(kind,))


def cb_dir_field(kind: str, action: str):
    s = ss()
    dir_commit()
    if action == "add":
        name = (s.get(f"dir_newf_{kind}") or "").strip()
        if name and name not in dir_cols(kind):
            s.dir_extra[kind].append(name)
            dir_set(kind, s.dir_df[kind])
        s[f"dir_newf_{kind}"] = ""
    else:
        name = s.get(f"dir_delf_{kind}")
        if name in s.dir_extra[kind]:
            s.dir_extra[kind].remove(name)
            dir_set(kind, s.dir_df[kind].drop(columns=[name], errors="ignore"))


def dir_excel():
    """Both lists as one workbook, built when the download is clicked (on another thread: the data is taken now)."""
    sheets = [(title, [(c, dir_label(c)) for c in dir_cols(kind)], ss().dir_df[kind])
              for kind, title in (("startup", "Startups"), ("partner", "Partners"))]

    def make() -> bytes:
        wb = Workbook()
        wb.remove(wb.active)
        for title, cols, df in sheets:
            rows = df.to_dict("records")
            ws = wb.create_sheet(title)
            for j, (c, label) in enumerate(cols, 1):
                cell = ws.cell(1, j, label)
                cell.fill, cell.font = _fill(C_HEAD), _f(10, True, C_HEAD_TXT)
                ws.column_dimensions[get_column_letter(j)].width = 40 if c in company.LONG or c == "One-liner" else 18
            for i, r in enumerate(rows, 2):
                for j, (c, _) in enumerate(cols, 1):
                    ws.cell(i, j, r.get(c, ""))
            ws.freeze_panes = "B2"
        buf = io.BytesIO()
        wb.save(buf)
        return buf.getvalue()
    return make


def dir_display_name(kind: str, r: dict) -> str:
    if kind == "startup":
        return r.get("Company (EN)") or r.get("Company (KR)") or "?"
    return r.get("Organisation") or "?"


def dir_history(kind: str, name: str) -> list[dict]:
    """Meetings this company has in the open event (and, in the team workspace, in every saved event)."""
    out, key = [], norm(name)
    who = "startup" if kind == "startup" else "host"
    other = "host" if who == "startup" else "startup"
    r = ss().get("result")
    if r and r.get("meetings"):
        cfg = EventConfig(**r["cfg"])
        for m in r["meetings"]:
            if norm(m[who]) == key:
                out.append({"event": cfg.name, "with": m[other], "when": f"{cfg.day_short(m['day'])} {fmt(m['start'])}",
                            "status": st_label(eff_status(Meeting(**m), cfg, ss().statuses, now_for(cfg)))})
    S = store()
    if S:
        cur = ss().get("event_id")
        for e in S.list_events():
            if e["id"] == cur:
                continue
            row = S.get(e["id"])
            try:
                d = json.loads(row["data"])
            except Exception:  # noqa: BLE001
                continue
            for m in (d.get("result") or {}).get("meetings", []) or []:
                if norm(m.get(who)) == key:
                    out.append({"event": e["name"], "with": m.get(other), "when": fmt(m.get("start", 0)), "status": ""})
    return out


def dir_to_event_row(kind: str, r: dict) -> dict:
    if kind == "startup":
        return {"Name": dir_display_name(kind, r), "Presenter": r.get("Presenter") or r.get("CEO (EN)") or r.get("CEO") or "",
                "Domain": r.get("Tags", "")}
    return {"Name": r.get("Organisation", ""), "Contact": r.get("Contact", ""),
            "Type": r.get("Type") if r.get("Type") in HOST_TYPES else "Investor",
            "Preferred Domains": r.get("Prefers", ""), "Only Domains": r.get("Only meets", ""),
            "Excluded Domains": r.get("Excludes", "")}


def cb_dir_to_event(role: str, mode: str):
    s = ss()
    kind = "startup" if role == "startup" else "partner"
    key_base, key_df = ("s_base", "s_df") if role == "startup" else ("h_base", "h_df")
    cur = s[key_df].copy()
    rows = s.dir_df[kind].to_dict("records")
    by_name = {}
    for r in rows:
        for n in (dir_display_name(kind, r), r.get("Company (KR)", "")):
            if n:
                by_name[norm(n)] = r
    if mode == "add":
        picked = s.get(f"dimp_{role}") or []
        new = [dir_to_event_row(kind, by_name[norm(n)]) for n in picked if norm(n) in by_name]
        have = {norm(v) for v in cur["Name"]}
        new = [r for r in new if norm(r["Name"]) not in have]
        out = pd.concat([cur, clean_frame(pd.DataFrame(new), role)], ignore_index=True) if new else cur
        s.flash = ("success", T("dir_added_to_event", n=len(new)))
    else:
        n_up = 0
        for i, name in enumerate(cur["Name"]):
            r = by_name.get(norm(name))
            if not r:
                continue
            for c, v in dir_to_event_row(kind, r).items():
                if c != "Name" and v and c in cur.columns:
                    cur.at[i, c] = v
            n_up += 1
        out = cur
        s.flash = ("success", T("dir_refreshed", n=n_up))
    s[key_base] = s[key_df] = clean_frame(out, role)
    s.ver += 1
    s[f"dimp_{role}"] = []


def dir_pick_popover(role: str, where):
    """In an event: bring companies in from the directory, or refresh their details from it."""
    kind = "startup" if role == "startup" else "partner"
    with where.popover(T("dir_from")):
        dir_pull()
        df = ss().dir_df[kind]
        if df.empty:
            st.caption(T("dir_empty_hint"))
            if PAGES.get("companies"):
                st.page_link(PAGES["companies"], label=T("dir_go"))
            return
        cur = ss().s_df if role == "startup" else ss().h_df
        have = {norm(v) for v in cur["Name"]}
        names = [dir_display_name(kind, r) for r in df.to_dict("records")]
        missing = [n for n in names if norm(n) not in have]
        st.caption(T("dir_from_cap", n=len(missing), t=len(names)))
        st.multiselect(T("dir_pick"), names, default=missing, key=f"dimp_{role}", label_visibility="collapsed",
                       placeholder=T("pick"))
        with st.container(horizontal=True):
            st.button(T("dir_add_btn"), key=f"dimp_go_{role}", type="primary", on_click=cb_dir_to_event, args=(role, "add"))
            st.button(T("dir_refresh_btn"), key=f"dimp_rf_{role}", on_click=cb_dir_to_event, args=(role, "refresh"),
                      help=T("dir_refresh_help"))


def matching_stats(event_ids: list) -> dict:
    """Meetings of the chosen business matching events, counted by live status, overall and per startup."""
    out = {"events": [], "total": 0, "by": {}, "partners": set(), "startups": {}, "meetings": [], "types": {}}
    S = store()

    def cfg_of(res: dict, data: dict | None) -> EventConfig | None:
        """The event's settings, enough to tell from the clock which meetings are over."""
        try:
            if res.get("cfg"):
                return EventConfig(**res["cfg"])
            if data:
                return EventConfig(days=data.get("days") or [{"label": "Day 1", "date": ""}],
                                   tz=(data.get("config") or {}).get("tz") or "Asia/Singapore")
        except Exception:  # noqa: BLE001
            pass
        return None

    def add(name: str, cfg: EventConfig | None, meetings: list, statuses: dict, hosts: list = ()):
        if not meetings:
            return
        out["events"].append(name)
        out["types"].update({str(x.get("Name") or "").strip(): x.get("Type") for x in hosts if x.get("Type") in HOST_TYPES})
        for m in meetings:
            if not isinstance(m, dict) or not m.get("startup") or not m.get("host"):
                continue
            mid = f"{m['startup']}|{m['host']}"
            stt = None
            if cfg:
                try:
                    stt = eff_status(Meeting(**m), cfg, statuses, now_for(cfg))
                except Exception:  # noqa: BLE001  (a meeting saved by an older version)
                    stt = None
            if stt is None:
                stt = statuses.get(mid) if statuses.get(mid) in STATUSES else "Scheduled"
            out["total"] += 1
            out["by"][stt] = out["by"].get(stt, 0) + 1
            out["partners"].add(m["host"])
            k = norm(m["startup"])
            e = out["startups"].setdefault(k, {"name": m["startup"], "total": 0, "done": 0, "noshow": 0, "by": {},
                                              "partners": []})
            day = cfg.day_date(m.get("day") or 0) if cfg else None
            out["meetings"].append({"startup": m["startup"], "key": k, "host": m["host"], "status": stt, "date": day.isoformat() if day else ""})
            e["total"] += 1
            e["by"][stt] = e["by"].get(stt, 0) + 1
            e["done"] += stt == "Done"
            e["noshow"] += stt == "No-Show"
            if stt == "Done":
                e["partners"].append(m["host"])

    for eid in event_ids or []:
        if eid == "current" or (S and eid == ss().get("event_id")):
            r = ss().get("result") or {}
            try:
                cfg = current_cfg() if "days_df" in ss() else cfg_of(r, None)
            except Exception:  # noqa: BLE001
                cfg = cfg_of(r, None)
            df = ss().get("h_df")
            sts = ss().get("statuses", {})
            add(ss().get("ev_name") or "Business matching", cfg, (r.get("meetings") or []) + missed_meetings(r.get("parked"), sts), sts,
                df.to_dict("records") if df is not None else ())
        elif S:
            row = S.get(eid)
            if not row or row.get("archived"):
                continue
            try:
                d = json.loads(row["data"])
            except Exception:  # noqa: BLE001
                continue
            res = d.get("result") or {}
            items = S.items(eid)
            sts = {i["item_id"]: i["value"] for i in items if i["kind"] == "status" and i["value"] in STATUSES}
            add(row.get("name") or "?", cfg_of(res, d), (res.get("meetings") or []) + missed_meetings(res.get("parked"), sts), sts,
                d.get("hosts") or [])
    return out


def today_events() -> list[dict]:
    """Shared events with meetings today, by the clock at the event."""
    S, out = store(), []
    evs = S.list_events() if S else []
    for e in evs:
        if event_today(e):
            tz, dates, _made, by_day = event_brief(e["id"], e["version"])
            today = now_for(EventConfig(tz=tz)).date().isoformat()
            if by_day.get(today):
                n, start = by_day[today]
                out.append({"id": e["id"], "name": event_names(evs)[e["id"]], "n": n, "start": fmt(start), "day": f"Day {dates.index(today) + 1}"})
    return out


def event_choices() -> list:
    S = store()
    if S:
        return list(event_names(S.list_events()).items())
    r = ss().get("result")
    return [("current", ss().get("ev_name") or "Business matching")] if r and r.get("meetings") else []


def dir_rows(kind: str) -> list[dict]:
    """The list as records for other pages (read only). Made once per table object."""
    init_dir()
    dir_pull()
    df = ss().dir_df[kind]
    memo = ss().setdefault("_dir_rows_memo", {})
    hit = memo.get(kind)
    if hit and hit[0] is df:
        return hit[1]
    rows = df.to_dict("records")
    memo[kind] = (df, rows)
    return rows


def dir_update(kind: str, name: str, fields: dict) -> None:
    """Fill in company details from another page (e.g. an intake summary), then save the directory."""
    init_dir()
    df = ss().dir_df[kind].copy()
    hit = [i for i, r in df.iterrows() if norm(dir_display_name(kind, r.to_dict())) == norm(name)]
    if not hit:
        row = {DIR_NAME[kind]: name, **fields}
        df = pd.concat([df, pd.DataFrame([row])], ignore_index=True)
    else:
        for c, v in fields.items():
            if c in df.columns:
                df.at[hit[0], c] = v
    dir_set(kind, df)
    dir_autosave()


def dir_save_contact(p: dict) -> bool:
    """Keep a person from the outreach list as a partner's contact. A partner that already has another contact
    keeps it and gets this person in its notes (returns False)."""
    init_dir()
    dir_pull()
    if "LinkedIn" not in dir_cols("partner"):
        ss().dir_extra["partner"] = ss().dir_extra["partner"] + ["LinkedIn"]
    df = dir_tidy(ss().dir_df["partner"], "partner")
    key = company.name_key(p["company"])
    row = next((r for r in df.to_dict("records") if company.name_key(r["Organisation"]) == key), None)
    mine = {"Contact": p["name"], "Title": p["title"], "Email": p["email"], "LinkedIn": p["linkedin"],
            "Outreach": p["status"]}
    kept = not row or not row["Contact"] or norm(row["Contact"]) == norm(p["name"])
    if not row:
        row = {"_id": f"n{uuid.uuid4().hex[:10]}", "Organisation": p["company"]}
        df = pd.concat([df, pd.DataFrame([row])], ignore_index=True)
    if kept:
        new = {f: v for f, v in mine.items() if v}
    else:
        line = ", ".join(x for x in (p["name"], p["title"], p["email"], p["linkedin"]) if x)
        new = {} if line in row["Notes"] else {"Notes": f"{row['Notes']}\n{line}".strip()}
    for f, v in new.items():
        df.loc[df["_id"] == row["_id"], f] = v
    dir_set("partner", df)
    dir_autosave()
    return kept


# --------------------------------------------------------------------------------------
# Companies: filters, the list on the left, the picked company's profile on the right
# --------------------------------------------------------------------------------------
def stage_text(code: str) -> str:
    return company.stage_label(code, lang()) if code else T("stage_none")


def md_safe(v) -> str:
    """Text shown through st.markdown: no accidental formatting."""
    out = str(v or "")
    for ch in ("\\", "*", "_", "`", "[", "]", "#", "<", ">", "$", "~", "|"):
        out = out.replace(ch, "\\" + ch)
    return out


def dir_row(kind: str, rid: str) -> dict | None:
    df = ss().dir_df[kind]
    hit = df.index[df["_id"] == rid]
    return df.loc[hit[0]].to_dict() if len(hit) else None


def pf_norm(kind: str, field: str, v) -> str:
    v = "" if v is None else str(v).strip()
    return company.normalize_stage(v) if kind == "startup" and field == "Stage" else v


def dir_set_cell(kind: str, rid: str, field: str, value) -> bool:
    """One field of one company, typed in its profile. True when it changed."""
    df = ss().dir_df[kind]
    hit = df.index[df["_id"] == rid]
    if not len(hit) or field not in df.columns:
        return False
    v = pf_norm(kind, field, value)
    if df.at[hit[0], field] == v:
        return False
    before = df
    df = df.copy()
    df.at[hit[0], field] = v
    ss().dir_df[kind] = ss().dir_base[kind] = df
    dir_note_renames(kind, before, df)
    return True


def dir_names(kind: str, df: pd.DataFrame) -> dict:
    return {r["_id"]: dir_display_name(kind, r) for r in df.to_dict("records") if r.get("_id")}


def dir_note_renames(kind: str, before: pd.DataFrame, after: pd.DataFrame) -> None:
    """Programs file a startup under its name: remember renames, so dir_apply_renames can follow them."""
    if kind != "startup":
        return
    a, b = dir_names(kind, before), dir_names(kind, after)
    for rid, old in a.items():
        new = b.get(rid)
        if new and "?" not in (old, new) and norm(old) != norm(new):
            ss().setdefault("dir_renames", []).append((old, new))


def dir_apply_renames() -> None:
    todo = ss().pop("dir_renames", None)
    if not todo or "dir_df" not in ss():
        return
    taken = [norm(n) for n in dir_names("startup", ss().dir_df["startup"]).values()]
    for old, new in todo:
        if taken.count(norm(new)) > 1:   # another company already has that name: leave the programs alone
            continue
        try:
            hit = programs.rename_startup(old, new)
        except Exception:  # noqa: BLE001
            hit = []
        if hit:
            ss().flash = ("success", T("dir_renamed", o=old, n=new, p=", ".join(hit)))


def pf_capture() -> None:
    """Profile boxes: copy what was typed into the directory at the start of every run, before anything is drawn
    (a click that leaves the page right after typing can deliver the value in a run of its own)."""
    reg = ss().get("pf_reg")
    if not reg or "dir_df" not in ss():
        return
    changed = False
    for key, e in list(reg.items()):
        if key not in ss():
            continue
        v = ss()[key]
        if isinstance(v, str) and v != e["shown"]:
            changed |= dir_set_cell(e["kind"], e["rid"], e["field"], v)
            e["shown"] = v
    if changed:
        ss().pf_dirty = True


PF_PH = {"Founded": "2021", "Employees": "12", "Location": "서울 강남구", "Biz No.": "000-00-00000",
         "Website": "https://", "Tags": "AI, B2B, Fintech", "Raised": "15억 원", "Last round": "2024.03 Seed 5억",
         "Revenue": "3억 원 (2024)", "Deck": "https://", "Booth": "A-12"}


def pf_long(v) -> bool:
    """More than a one-line box can show: several lines, or a long sentence (an address stays on one line)."""
    v = str(v or "").strip()
    return "\n" in v or (len(v) > 60 and " " in v)


def pf_box(where, kind: str, rid: str, field: str, cur: str, reg: dict) -> None:
    """One profile field. Its key carries a generation, so a value changed elsewhere (a teammate, an import)
    draws the box again from the directory instead of showing what the box held before."""
    gen, ep = ss().get("pf_gen", 0), ss().setdefault("pf_ep", {})
    area = field in company.LONG or pf_long(cur)
    base = f"{kind}|{rid}|{field}" + ("|area" if area and field not in company.LONG else "")
    key = f"pf{gen}.{ep.get(base, 0)}|{base}"
    e = (ss().get("pf_reg") or {}).get(key)
    if e and key in ss() and ss()[key] == e["shown"] and pf_norm(kind, field, e["shown"]) != cur:
        ep[base] = ep.get(base, 0) + 1
        key = f"pf{gen}.{ep[base]}|{base}"
    lab, hp = dir_label(field), (T(DIR_HELP[field]) if field in DIR_HELP else None)
    if kind == "startup" and field == "Stage":
        opts = [""] + company.STAGES + ([cur] if cur and cur not in company.STAGES else [])
        v = where.selectbox(lab, opts, index=opts.index(cur) if cur in opts else 0, key=key, format_func=stage_text,
                            help=hp)
    elif kind == "partner" and field == "Type":
        opts = [""] + list(HOST_TYPES) + ([cur] if cur and cur not in HOST_TYPES else [])
        v = where.selectbox(lab, opts, index=opts.index(cur) if cur in opts else 0, key=key, help=hp,
                            format_func=lambda o: o or T("pf_type_none"))
    elif kind == "partner" and field == "Outreach":
        opts = OUTREACH + ([cur] if cur and cur not in OUTREACH else [])
        v = where.selectbox(lab, opts, index=opts.index(cur) if cur in opts else 0, key=key, help=hp,
                            format_func=outreach_label, disabled=viewer())
    elif area:
        v = where.text_area(lab, value=cur, key=key, help=hp, height="content" if cur else 96)
    else:
        ph = PF_PH.get(field)
        v = where.text_input(lab, value=cur, key=key, help=hp,
                             placeholder=(ph if ph in ("https://",) else T("eg", x=ph)) if ph else None)
    reg[key] = {"kind": kind, "rid": rid, "field": field, "shown": v if isinstance(v, str) else cur}


def pf_fields(kind: str, rid: str, r: dict, fields: list[str], reg: dict) -> None:
    """Short fields two to a row; sentences and longer texts across the whole width, once the open row is full."""
    row, i, later = None, 0, []

    def box(where, f):
        pf_box(where, kind, rid, f, r.get(f, "") or "", reg)

    for f in fields:
        if f in company.LONG or f in company.WIDE or pf_long(r.get(f)):
            later.append(f)
        else:
            if i % 2 == 0:
                row = st.columns(2)
            box(row[i % 2], f)
            i += 1
        if i % 2 == 0:
            for x in later:
                box(st, x)
            later = []
    for x in later:
        box(st, x)


def pf_read(kind: str, r: dict, fields: list[str]) -> None:
    """The same fields for someone who only looks: what is filled in, as text instead of boxes."""
    say = {"Stage": stage_text, "Outreach": outreach_label}
    cells, i, later = [], 0, []
    for f in fields:
        v = str(r.get(f) or "").strip()
        if not v or f == "Logo":   # the logo is in the header
            continue
        cell = pf_cell(dir_label(f), say[f](v) if f in say else v)
        if f in company.LONG or f in company.WIDE or pf_long(v):
            later.append(f'<div class="w">{cell}</div>')
        else:
            cells.append(cell)
            i += 1
        if i % 2 == 0:
            cells, later = cells + later, []
    if cells + later:
        st.html(f'<div class="pf-read">{"".join(cells + later)}</div>')
    else:
        st.caption(T("pf_none"))


def pf_names(r: dict) -> list[str]:
    return [n for n in (r.get("Company (EN)"), r.get("Company (KR)")) if n]


def pf_history_of(r: dict, fresh: bool = False) -> list[dict]:
    """The programs this startup took part in (kept for a minute, so typing in its profile stays quick)."""
    cache = ss().setdefault("pf_hist", {})
    k = tuple(sorted(norm(n) for n in pf_names(r)))
    hit = cache.get(k)
    if hit and not fresh and _time.time() - hit[0] < 60:
        return hit[1]
    try:
        ss()["_pg_cache"] = {}
        data = programs.company_history(pf_names(r))
    except Exception:  # noqa: BLE001
        data = []
    cache[k] = (_time.time(), data)
    return data


def cb_dir_add(kind: str):
    s = ss()
    name = " ".join((s.get(f"dir_new_{kind}") or "").split())
    if not name:
        return
    df = s.dir_df[kind]
    for r in df.to_dict("records"):
        if norm(name) in {norm(x) for x in ([r.get("Company (EN)"), r.get("Company (KR)")] if kind == "startup"
                                             else [r.get("Organisation")]) if x}:
            s[f"dir_sel_{kind}"] = r["_id"]
            s.dir_list_ep = s.get("dir_list_ep", 0) + 1     # the list shows the pick, not the last click
            s.flash = ("info", T("dir_exists", n=name))
            s[f"dir_new_{kind}"] = ""
            return
    if kind == "startup":
        field = "Company (KR)" if any("가" <= ch <= "힣" for ch in name) else "Company (EN)"
    else:
        field = "Organisation"
    rid = f"n{uuid.uuid4().hex[:10]}"
    dir_set(kind, pd.concat([df, pd.DataFrame([{"_id": rid, field: name}])], ignore_index=True))
    s[f"dir_sel_{kind}"] = rid
    for k in (f"dir_q_{kind}", f"dir_stage_{kind}", f"dir_tag_{kind}"):   # make sure the new one is on screen
        s.pop(k, None)
    s.dir_view = "list"
    s[f"dir_new_{kind}"] = ""
    s.flash = ("success", T("dir_added", n=name))


def cb_dir_delete(kind: str, rid: str):
    s = ss()
    r = dir_row(kind, rid)
    if not r:
        return
    df = s.dir_df[kind]
    ids = list(df["_id"])
    i = ids.index(rid)
    dir_set(kind, df[df["_id"] != rid])
    rest = [x for x in ids if x != rid]
    s[f"dir_sel_{kind}"] = rest[min(i, len(rest) - 1)] if rest else None
    s.flash = ("success", T("pf_deleted", n=dir_display_name(kind, r)))


def cb_dir_clear(kind: str):
    for k in (f"dir_q_{kind}", f"dir_stage_{kind}", f"dir_tag_{kind}"):
        ss().pop(k, None)
    dir_commit()


def dir_booklet_md(rows: list[dict], title: str, contacts: bool) -> str:
    return docgen.company_booklet(rows, lang(), title, contacts=contacts)


def cb_dir_pick(kind: str, rid: str):
    ss()[f"dir_sel_{kind}"] = rid


def photo_thumbs(kind: str) -> dict:
    """Small round pictures for the list, made once from each saved photo."""
    import base64
    try:
        docs = programs.Docs().list("photo", kind, with_data=True)
    except Exception:  # noqa: BLE001
        return {}
    cache = ss().setdefault("_thumbs", {})
    out = {}
    for d in docs:
        img = (d.get("data") or {}).get("img") or ""
        if not img:
            continue
        rid = d["id"].split(":", 1)[-1]
        k = (rid, d.get("version"))
        if k not in cache:
            try:
                from PIL import Image
                im = Image.open(io.BytesIO(base64.b64decode(img))).convert("RGB")
                im.thumbnail((84, 84))
                buf = io.BytesIO()
                im.save(buf, "JPEG", quality=82)
                cache[k] = "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()
            except Exception:  # noqa: BLE001
                cache[k] = ""
        if cache[k]:
            out[rid] = cache[k]
    return out


def dir_list(kind: str, view: pd.DataFrame, where) -> str:
    """The list: one row per company that lights up under the mouse; a click opens its profile on the right.
    The pick is kept by id, not by row number."""
    recs = view.to_dict("records")
    ids = [r["_id"] for r in recs]
    sk = f"dir_sel_{kind}"
    cur = ss().get(sk)
    if cur not in ids:
        cur = ids[0]
        ss()[sk] = cur
    thumbs = photo_thumbs(kind)
    logos = logos_for([str(r.get("Logo") or "").strip() for r in recs if r["_id"] not in thumbs])
    lg = ss().get("pf_lang_view") or lang()
    with ui.picks("dir", len(ids), where):
        for i, r in enumerate(recs, 1):
            rid = r["_id"]
            name = dir_display_name(kind, r)
            if kind == "startup":
                kr = r.get("Company (KR)") if r.get("Company (EN)") else ""
                sub = pf_in(r, "One-liner", lg) or pf_in(r, "One-liner", "en" if lg == "ko" else "ko") \
                    or str(r.get("Description") or "").strip().split("\n")[0]
                side = stage_text(r["Stage"]) if r.get("Stage") else ""
            else:
                kr = r.get("Type") or ""
                want = str(r.get("요청 스타트업") or "").strip()   # filled for CES exhibitors our startups asked for
                sub = (T("pt_wanted_by", n=want) if want else
                       " · ".join(x for x in (r.get("Contact"), r.get("Country")) if x))
                side = outreach_label(r.get("Outreach") or "") if r.get("Outreach") else ""
            ava = ui.avatar(name, thumbs.get(rid, ""), logos.get(str(r.get("Logo") or "").strip(), ""), company=True)
            body = ui.pick_row(name, sub, kr, ava, esc(side), rid == cur, i, of=len(ids))
            ui.tap(f"dl_{rid}", body, name, cb_dir_pick, (kind, rid))
    return cur


PF_TILES = {"startup": ["Founded", "Employees", "Location", "Raised", "Revenue"], "partner": []}


def pf_tile_fields(kind: str, r: dict) -> list[str]:
    """Key numbers shown as tiles: only short answers. A paragraph written in the Revenue box, say, stays with
    the other details, where it has the whole width."""
    out = []
    for f in PF_TILES[kind]:
        v = str(r.get(f) or "").strip()
        if v and len(v) <= 28 and "\n" not in v:
            out.append(f)
    return out


def esc(v) -> str:
    import html
    return html.escape(str(v or ""), quote=True)


@st.cache_resource(show_spinner=False)
def _logo_cache() -> dict:
    return {}


STATIC_CACHE = Path(__file__).parent / "static" / "cache"


def static_url(data: bytes, ext: str) -> str:
    """A picture as a file served with the app, named by its content. The browser fetches it once and keeps it,
    instead of the picture travelling as text inside every page update."""
    name = f"{hashlib.sha1(data).hexdigest()[:24]}.{ext}"
    path = STATIC_CACHE / name
    try:
        if not path.exists():
            STATIC_CACHE.mkdir(parents=True, exist_ok=True)
            tmp = path.with_name(name + f".{uuid.uuid4().hex[:6]}.tmp")
            tmp.write_bytes(data)
            tmp.replace(path)
    except OSError:   # a read-only disk: the picture travels as text, as before
        import base64
        return f"data:image/{'jpeg' if ext == 'jpg' else ext};base64," + base64.b64encode(data).decode()
    return f"app/static/cache/{name}"


def _logo_fetch(url: str) -> str:
    """A logo picture from its address, fetched by the server (sites often refuse pictures shown straight from
    another page), made at most 240 px wide, as a served file; '' when it cannot be had."""
    import urllib.request
    from PIL import Image
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (Cohort)", "Accept": "image/*"})
    raw = urllib.request.urlopen(req, timeout=5).read(4_000_000)
    im = Image.open(io.BytesIO(raw))
    im = im.convert("RGBA")
    im.thumbnail((240, 240))
    buf = io.BytesIO()
    im.save(buf, "PNG")
    return static_url(buf.getvalue(), "png")


def logos_for(urls) -> dict:
    """url -> served picture for every logo asked for, fetched side by side the first time; a failed one is tried
    again after an hour (and one whose file went missing, after a restart, at once)."""
    cache = _logo_cache()
    now = _time.time()
    todo = [u for u in dict.fromkeys(u for u in urls if u and u.startswith("http"))
            if u not in cache or (not cache[u][1] and now - cache[u][0] > 3600)
            or (cache[u][1].startswith("app/static/") and not (STATIC_CACHE / cache[u][1].rsplit("/", 1)[-1]).exists())]
    if todo:
        from concurrent.futures import ThreadPoolExecutor

        def one(u):
            try:
                return u, _logo_fetch(u)
            except Exception:  # noqa: BLE001
                return u, ""
        with ThreadPoolExecutor(max_workers=12) as ex:
            for u, d in ex.map(one, todo):
                cache[u] = (now, d)
    return {u: cache[u][1] for u in urls if u in cache and cache[u][1]}


def pf_logo(r: dict) -> str:
    u = str(r.get("Logo") or "").strip()
    return logos_for([u]).get(u, "") if u else ""


def pf_photo(kind: str, rid: str) -> str:
    """The company's photo (a CEO headshot or a logo) as a data URL, or '' when there is none."""
    try:
        d, _, _ = programs.Docs().get("photo", f"{kind}:{rid}")
    except Exception:  # noqa: BLE001
        return ""
    img = (d or {}).get("img") or ""
    return f"data:image/jpeg;base64,{img}" if img else ""


def pf_photo_put(kind: str, rid: str, img: str) -> bool:
    docs = programs.Docs()
    for _ in range(3):   # someone changed it at the same moment: take their version and try again
        if docs.put("photo", f"{kind}:{rid}", {"img": img}, docs.version("photo", f"{kind}:{rid}"), kind) is not None:
            return True
        if docs.S:
            docs.S.forget()
    return False


def cb_pf_photo(kind: str, rid: str, key: str):
    """A picture comes in any size and orientation; it is kept as a small square JPEG."""
    import base64
    from PIL import Image, ImageOps
    f = ss().get(key)
    if not f:
        return
    try:
        im = ImageOps.exif_transpose(Image.open(f)).convert("RGB")
        side = min(im.size)
        left, top = (im.width - side) // 2, max(0, (im.height - side) // 3)   # faces sit in the upper part
        im = im.crop((left, top, left + side, top + side)).resize((320, 320), Image.LANCZOS)
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=86, optimize=True)
        ok = pf_photo_put(kind, rid, base64.b64encode(buf.getvalue()).decode())
        ss().pop("_thumbs", None)
        ss().flash = ("success", T("pf_photo_saved")) if ok else ("error", T("pf_photo_fail", e="conflict"))
    except Exception as e:  # noqa: BLE001
        ss().flash = ("error", T("pf_photo_fail", e=e))
    ss().pf_photo_ep = ss().get("pf_photo_ep", 0) + 1   # a fresh, empty upload box


def cb_pf_photo_remove(kind: str, rid: str):
    if pf_photo_put(kind, rid, ""):
        ss().flash = ("success", T("pf_photo_removed"))


def pf_header(kind: str, rid: str, r: dict) -> None:
    """The top of a profile: photo, name, who and where, stage and fields, the one-liner, then key numbers."""
    name = dir_display_name(kind, r)
    photo = pf_photo(kind, rid)
    if kind == "startup":
        bits = [r.get("Company (KR)") if r.get("Company (EN)") else "", f"{T('pf_ceo')} {r['CEO']}" if r.get("CEO") else ""]
        chips = ([stage_text(r["Stage"])] if r.get("Stage") else []) + company.tags_of(r.get("Tags"))[:6]
        lg = ss().get("pf_lang_view") or lang()
        line = pf_in(r, "One-liner", lg) or pf_in(r, "One-liner", "en" if lg == "ko" else "ko")
    else:
        bits = [r.get("Type") or "", r.get("Country") or "", " ".join(x for x in (r.get("Contact"), r.get("Title")) if x),
                r.get("CES 위치") or ""]
        chips, line = company.tags_of(r.get("Prefers"))[:6], ""
    meta = [esc(b) for b in bits if b]
    web = str(r.get("Website") or "").strip()
    if web and " " not in web and "." in web:
        url = web if web.lower().startswith(("http://", "https://")) else f"https://{web}"
        meta.append(f'<a href="{esc(url)}" target="_blank" rel="noopener">{esc(web.split("://")[-1].rstrip("/"))}</a>')
    with st.container(key="pf_head", horizontal=True, vertical_alignment="top", gap="small"):
        st.html(f'<div class="pf-top">{ui.avatar(name, photo, "" if photo else pf_logo(r), big=True, company=True)}<div class="grow">'
                f'<h2>{esc(name)}</h2><p>{" · ".join(meta)}</p>'
                + (f'<div class="u-chips">{"".join(f"<span>{esc(c)}</span>" for c in chips)}</div>' if chips else "")
                + "</div></div>")
        with st.popover("", icon=":material/more_horiz:", help=T("pf_more"), key="dots_pf", width="content"):
            if kind == "startup":
                md = docgen.company_onepager(r, lang(), pf_history_of(r))
                st.download_button(T("pf_onepager"), programs.deferred_hwpx(md),
                                   programs.fname(T("pf_onepager_file", n=name)), mime=programs.HWPX_MIME,
                                   on_click="ignore", key=f"pf_dl_{rid}", help=T("pf_onepager_help"))
            if not viewer():   # the picture and deleting are for editors
                ui.head(T("pf_photo"), T("pf_photo_help"))
                up = f"pf_photo_up_{rid}_{ss().get('pf_photo_ep', 0)}"
                st.file_uploader(T("pf_photo_up"), type=["jpg", "jpeg", "png", "webp"], key=up,
                                 on_change=cb_pf_photo, args=(kind, rid, up), label_visibility="collapsed", max_upload_size=ui.MAX_UPLOAD)
                if photo:
                    st.button(T("pf_photo_remove"), key=f"pf_photo_rm_{rid}", type="tertiary",
                              on_click=cb_pf_photo_remove, args=(kind, rid))
                ui.head(T("pf_delete"), T("pf_delete_q", n=name))
                st.button(T("pf_delete_go"), key=f"red_pf_del_{rid}", on_click=cb_dir_delete, args=(kind, rid))
    if line:
        st.html(f'<p class="pf-line">{esc(line)}</p>')
    facts = [(dir_label(f), str(r.get(f)).strip()) for f in pf_tile_fields(kind, r)]
    if facts:
        st.html('<div class="pf-facts">' + "".join(f"<div><span>{esc(a)}</span><b>{esc(b)}</b></div>" for a, b in facts) + "</div>")


PF_IN_HEADER = {"startup": {"Company (EN)", "Company (KR)", "CEO", "Founded", "Location", "Website", "Stage", "Tags",
                            "One-liner", "One-liner (KR)", "Description", "Description (KR)", "Product"},
                "partner": {"Organisation", "Type", "Country", "Contact", "Title", "Prefers"}}


def pf_text(v) -> str:
    """Line breaks kept, and a blank line still starts a new paragraph."""
    paras = re.split(r"\n\s*\n", str(v or "").strip())
    return "\n\n".join("  \n".join(md_safe(x.strip()) for x in p.splitlines() if x.strip()) for p in paras if p.strip())


LANG_NAME = {"ko": "한국어", "en": "English"}
BILINGUAL = {"One-liner": ("One-liner (KR)", "One-liner"), "Description": ("Description (KR)", "Description")}


def pf_in(r: dict, base: str, lg: str) -> str:
    """A text in the chosen language: Korean lives in '... (KR)', English in the plain field."""
    ko, en = BILINGUAL[base]
    return str(r.get(ko if lg == "ko" else en) or "").strip()


def cb_pf_translate(kind: str, rid: str, to: str):
    r = dir_row(kind, rid) or {}
    src = "en" if to == "ko" else "ko"
    try:
        for base, (ko, en) in BILINGUAL.items():
            text = pf_in(r, base, src)
            if text and not pf_in(r, base, to):
                dir_set_cell(kind, rid, ko if to == "ko" else en, ai.translate(text, to))
        ss().pf_dirty = True
        ss().flash = ("success", T("pf_translated"))
    except Exception as e:  # noqa: BLE001
        ss().flash = ("error", T("pf_translate_fail", e=e))


GLANCE_SHORT = 320   # a longer description shows its opening first, with Read more


def pf_glance_text(text: str, full: bool) -> tuple[str, bool]:
    """The opening of a long text, cut at a paragraph or sentence end. Returns (text, was it cut)."""
    text = str(text or "").strip()
    if full or len(text) <= GLANCE_SHORT:
        return text, False
    paras = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    out = ""
    for p in paras:
        if out and len(out) + len(p) > GLANCE_SHORT:
            break
        out = f"{out}\n\n{p}" if out else p
    if len(out) > GLANCE_SHORT + 120:   # one very long paragraph: stop at a sentence end
        cut = max(out.rfind(m, 0, GLANCE_SHORT + 40) for m in (". ", "다. ", "요. ", ".\n"))
        out = (out[:cut + 1] if cut > 120 else out[:GLANCE_SHORT]).rstrip() + " …"
    return out, len(out.rstrip(" …")) < len(text)


def cb_pf_more(rid: str):
    ss()[f"pf_full_{rid}"] = not ss().get(f"pf_full_{rid}")


def pf_cell(label: str, value: str) -> str:
    """A name in grey with its value below; mail and web addresses can be clicked."""
    lines = [x.strip() for x in str(value).splitlines() if x.strip()]
    mails = re.findall(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", value)
    if mails and len("".join(mails)) >= len(re.sub(r"[\s,;/]", "", value)) * 0.8:   # only addresses
        val = "<br>".join(f'<a href="mailto:{esc(m)}">{esc(m)}</a>' for m in mails)
    else:
        val = "<br>".join(f'<a href="{esc(x)}" target="_blank" rel="noopener">{esc(x.split("://", 1)[1].rstrip("/"))}</a>'
                          if re.fullmatch(r"https?://\S+", x) else esc(x) for x in lines)
    return f'<div class="pf-kv"><span>{esc(label)}</span><div>{val}</div></div>'


def pf_kv_html(items: list[tuple[str, str]]) -> str:
    return '<div class="pf-kvs">' + "".join(pf_cell(k, v) for k, v in items) + "</div>"


def pf_overview(kind: str, r: dict) -> None:
    """Only what someone needs at a glance: what the company does (Korean or English), who to talk to, and its
    deck and other links. Everything else lives in the tabs, where it can also be edited."""
    rid = r["_id"]
    if kind == "startup":
        ss().setdefault("pf_lang_view", lang())
        lg = st.segmented_control(T("pf_lang"), ["ko", "en"], key="pf_lang_view", required=True,
                                  format_func=LANG_NAME.get, label_visibility="collapsed") or "ko"
        other = "en" if lg == "ko" else "ko"
        desc = pf_in(r, "Description", lg)
        missing = not desc and bool(pf_in(r, "Description", other) or (not pf_in(r, "One-liner", lg)
                                                                         and pf_in(r, "One-liner", other)))
        desc = desc or pf_in(r, "Description", other)
        full = bool(ss().get(f"pf_full_{rid}"))
        if desc:
            shown, cut = pf_glance_text(desc, full)
            with st.container(gap="xsmall"):
                ui.head(dir_label("Description"))
                st.markdown(pf_text(shown))
                if cut or full:
                    st.button(T("pf_read_less" if full else "pf_read_more"), key=f"pf_more_{rid}", type="tertiary",
                              on_click=cb_pf_more, args=(rid,))
        else:
            st.caption(T("pf_no_desc"))
        if missing:
            row = st.container(horizontal=True, vertical_alignment="center")
            row.caption(T("pf_no_trans", l=LANG_NAME[lg]))
            if ai.available():
                row.button(T("pf_translate"), key=f"pf_tr_{rid}_{lg}", type="tertiary", on_click=cb_pf_translate,
                           args=(kind, rid, lg))
        contact = [("Contact", r.get("Contact")), ("Email", r.get("Email")), ("Phone", r.get("Phone"))]
    else:
        if str(r.get("Notes") or "").strip():   # for a partner: who asked to meet them and why
            with st.container(gap="xsmall"):
                ui.head(T("pt_notes"))
                st.markdown(pf_text(r["Notes"]))
        contact = [("Contact", " ".join(x for x in (r.get("Contact"), r.get("Title")) if x)),
                   ("Email", r.get("Email")), ("Phone", r.get("Phone"))]
    contact = [(dir_label(f), str(v).strip()) for f, v in contact if str(v or "").strip()]
    links = []
    for f in dir_cols(kind):
        v = str(r.get(f) or "").strip()
        urls = re.findall(r"https?://\S+", v)
        if f not in ("Website", "Logo") and urls and len(" ".join(urls)) >= len(v) * 0.6:   # the box holds a link, not a story
            links.append((f, urls[0].rstrip(").,")))
    if contact:
        ui.head(T("pf_contact_h"))
        st.html(pf_kv_html(contact))
    if links:
        ui.head(T("pf_links"))
        st.html('<div class="pf-links">' + "".join(
            f'<a href="{esc(u)}" target="_blank" rel="noopener">{esc(dir_label(f))}</a>' for f, u in links) + "</div>")


def pf_history(kind: str, r: dict) -> None:
    if kind == "startup":
        hist = pf_history_of(r, fresh=True)
        ui.section(T("pf_programs"), count=len(hist))
        if hist:
            st.dataframe(pd.DataFrame([{
                T("pf_h_program"): h["name"],
                T("pf_h_period"): f"{h.get('start') or ''} ~ {h.get('end') or ''}".strip(" ~"),
                T("pf_h_intake"): T("pf_intake_done") if h.get("intake") == "done" else T("pf_intake_todo"),
                T("pf_h_meet"): f"{h.get('meetings', 0)} ({h.get('done', 0)})",
                T("pf_h_out"): ", ".join(f"{o['type']} ({o['partner']})" if o.get("partner") else o["type"]
                                         for o in h.get("outcomes") or [])} for h in hist]),
                hide_index=True, width="stretch")
            with st.container(horizontal=True):
                for h in hist:
                    if st.button(T("pf_open", n=h["name"]), key=f"pf_go_{h['id']}", type="tertiary"):
                        programs.cb_open(h["id"])
                        st.switch_page(PAGES["programs"])
        else:
            st.caption(T("pf_no_programs"))
    hist = dir_history(kind, dir_display_name(kind, r))
    ui.section(T("dir_history"), count=len(hist))
    if hist:
        st.dataframe(pd.DataFrame(hist).rename(columns={"event": T("dir_h_event"), "with": T("dir_h_with"),
                                                        "when": T("dir_h_when"), "status": T("dir_h_status")}),
                     hide_index=True, width="stretch")
    else:
        st.caption(T("dir_no_history"))


def dir_profile_panel(kind: str, rid: str, where) -> None:
    r = dir_row(kind, rid)
    if not r:
        return
    reg = {k: e for k, e in (ss().get("pf_reg") or {}).items() if k in ss()}   # last run's boxes, one run more
    with ui.card("profile", where):
        pf_header(kind, rid, r)
        groups = [(g, list(fs)) for g, fs in company.GROUPS[kind]]
        extra = [c for c in dir_cols(kind) if c not in DIR_FIELDS[kind]]
        if extra:
            groups[-1][1].extend(extra)
        labels = [T("pf_overview")] + [T("pf_" + g) for g, _ in groups] + \
            [T("pf_history" if kind == "startup" else "pf_meetings")]
        tabs = st.tabs(labels, key=f"pf_tab_{kind}", on_change="rerun")
        if tabs[0].open is not False:
            with tabs[0]:
                pf_overview(kind, r)
        for (g, fields), tab in zip(groups, tabs[1:]):
            if tab.open is False:
                continue
            with tab:
                if viewer():
                    pf_read(kind, r, fields)
                    continue
                if g == "notes" and extra:
                    pf_fields(kind, rid, r, [f for f in fields if f not in extra], reg)
                    st.caption(T("pf_extra"))
                    pf_fields(kind, rid, r, extra, reg)
                else:
                    pf_fields(kind, rid, r, fields, reg)
                st.caption(T("pf_autosave"))
        if tabs[-1].open is not False:
            with tabs[-1]:
                pf_history(kind, r)
    ss()["pf_reg"] = reg


def cb_src_delete(sid: str):
    programs.Docs().archive("source", sid)


def dir_sources(kind: str) -> None:
    """The original files, as uploaded: who brought each in and when, a look inside, and the file itself."""
    import base64
    ui.section(T("src_title"), T("src_cap"))
    try:
        docs = programs.Docs().list("source", kind, with_data=True)
    except Exception:  # noqa: BLE001
        docs = []
    if not docs:
        with ui.card("src"):
            ui.empty(T("src_empty_t"), T("src_empty"))
        return
    folds = ui.card("folds_src", gap=None)
    for i, d in enumerate(docs):
        data = d.get("data") or {}
        sheets = data.get("sheets") or {}
        rows = sum(len(v.get("rows") or []) for v in sheets.values())
        when = ui.when(d.get("updated_at") or _time.time())
        with folds.expander(md_safe(data.get("filename") or d.get("name")), expanded=i == 0):
            top = st.container(horizontal=True, vertical_alignment="center")
            top.caption(T("src_meta", who=d.get("updated_by") or "?", when=when, n=rows))
            if data.get("b64"):
                top.download_button(T("src_download"), base64.b64decode(data["b64"]), data.get("filename") or "file.xlsx",
                                    key=f"src_dl_{d['id']}", on_click="ignore")
            else:
                top.caption(T("src_big", mb=round((data.get("size") or 0) / 1e6, 1)))
            top.button(T("src_delete"), key=f"quiet_src_rm_{d['id']}", type="tertiary", on_click=cb_src_delete, args=(d["id"],))
            names = list(sheets)
            pick = names[0] if len(names) == 1 else st.segmented_control(
                T("src_sheet"), names, key=f"src_sh_{d['id']}", default=names[0]) or names[0]
            if pick in sheets:
                sh = sheets[pick]
                st.dataframe(pd.DataFrame(sh.get("rows") or [], columns=sh.get("cols") or None), hide_index=True,
                             width="stretch", height=min(420, 38 + 35 * len(sh.get("rows") or [])))


# ---------------------------------------------------------------- outreach to partners
NUM_WORDS = ["no", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten"]
_ORG_TAIL = re.compile(r",?\s+(?:Inc\.?|LLC|Ltd\.?|Co\.?,?\s*Ltd\.?|Corporation|Corp\.?|GmbH|Limited|B\.?V\.?|LP|LLP)$", re.I)


def org_short(name: str) -> str:
    n = str(name or "").strip()
    for _ in range(2):
        n = _ORG_TAIL.sub("", n).strip()
    return n


def en_part(v) -> str:
    """'PoC or pilot / PoC·파일럿, Investment / 투자 유치' -> 'PoC or pilot, Investment'."""
    out = []
    for piece in re.split(r"[,\n]", str(v or "")):
        p = piece.split(" / ")[0].strip()
        if p and not company._hangul(p) and p not in out:
            out.append(p)
    return ", ".join(out)


def asking_startups(r: dict) -> list[dict]:
    """The startups that named this partner, in the order they were listed."""
    want = str(r.get("요청 스타트업") or "")
    if not want:
        return []
    hits = []
    for s_ in ss().dir_df["startup"].to_dict("records"):
        n = str(s_.get("Company (EN)") or "").strip()
        if n and n in want:
            hits.append((want.index(n), s_))
    return [s_ for _, s_ in sorted(hits, key=lambda x: x[0])]


def outreach_texts(r: dict, sender: str, title: str, booths: str) -> tuple[str, str, str]:
    """(subject, email body, LinkedIn note) for one partner."""
    org = org_short(r.get("Organisation"))
    first = str(r.get("Contact") or "").strip().split()
    hi = f"Hi {first[0]}," if first and not company._hangul(first[0]) else "Hi there,"
    sts = asking_startups(r)
    names = [org_short(x.get("Company (EN)")) for x in sts]
    n = len(sts)
    who = f"{sender}, {title}" if title else sender
    if n == 1:
        subject = f"CES 2027: {names[0]} would like to meet {org}"
        lead = f"one of them, {names[0]}, asked to meet {org} specifically"
    else:
        subject = f"CES 2027: {n} Korean startups would like to meet {org}"
        lead = f"{NUM_WORDS[n] if n < len(NUM_WORDS) else n} of them asked to meet {org} specifically"
    lines = []
    for x in sts:
        nm = org_short(x.get("Company (EN)"))
        booth = re.search(r"\d{5}", str(x.get("Booth") or ""))
        about = str(x.get("One-liner") or "").strip().rstrip(".")
        deals = en_part(x.get("Top deal types you want at CES"))
        line = f"- {nm}" + (f" (booth {booth.group(0)})" if booth else "") + (f": {about}." if about else ".")
        if deals:
            line += f" Looking for: {deals}."
        lines.append(line)
    loc = str(r.get("CES 위치") or "").strip()
    body = "\n".join([
        hi, "",
        f"I'm {who}. We're bringing 33 startups from Daejeon, Korea to CES 2027 (Las Vegas, January 6-9), and {lead}:",
        "", *lines, "",
        "Would you, or the right person on your team, have 20 minutes during the show? "
        + (f"We're happy to come to you at {loc}" if loc else "We're happy to come to you")
        + (f", or you're welcome at our booths in {booths}." if booths else "."),
        "", "I can send short decks ahead of time.", "", "Best regards,", sender] + ([title] if title else []))
    short = ", ".join(names[:3]) + (f" and {n - 3} more" if n > 3 else "")
    note = (f"{hi} I'm {sender} at Plug and Play. {short} from our Korean startup delegation would like to meet "
            f"{org} at CES 2027 (Jan 6-9). Could we set up 20 minutes at the show?")
    if len(note) > 300:
        note = (f"{hi} I'm {sender} at Plug and Play. {n} startups from our Korean delegation would like to meet "
                f"{org} at CES 2027 (Jan 6-9). Could we set up 20 minutes at the show?")
    return subject, body, note


def cb_or_status(rid: str, value: str):
    if dir_set_cell("partner", rid, "Outreach", value):
        ss().pf_dirty = True


def cb_or_pick(rid: str):
    ss().or_sel = rid


def cb_or_status_box(rid: str, key: str):
    cb_or_status(rid, ss().get(key) or "")


def dir_outreach(view: pd.DataFrame) -> None:
    """Every partner on the left with where it stands; on the right the message, ready to copy, and ways to send it."""
    import csv
    from urllib.parse import quote
    s = ss()
    recs = view.to_dict("records")
    s.setdefault("or_sender", me() if me() != "someone" else "")
    s.setdefault("or_sender_title", "Plug and Play")
    s.setdefault("or_booths", "Eureka Park (Venetian Expo Hall G 62833) and the Korea Pavilion (Venetian Expo Halls A-D 50423)")
    counts = Counter(r.get("Outreach") or "" for r in recs)
    bar = st.container(horizontal=True, horizontal_alignment="distribute", vertical_alignment="center")
    flt = bar.segmented_control("or_status", ["*"] + OUTREACH, key="or_filter", default="*",
                                format_func=lambda o: f"{T('or_all')} {len(recs)}" if o == "*" else
                                f"{outreach_label(o)} {counts.get(o, 0)}", label_visibility="collapsed", required=True) or "*"
    acts = bar.container(horizontal=True, vertical_alignment="center", width="content")
    with acts.popover(T("or_settings")):
        st.text_input(T("or_sender"), key="or_sender")
        st.text_input(T("or_sender_title"), key="or_sender_title")
        st.text_input(T("or_booths"), key="or_booths")
    sender, title, booths = s.or_sender.strip() or "Jay", s.or_sender_title.strip(), s.or_booths.strip()
    rows = [r for r in recs if flt == "*" or (r.get("Outreach") or "") == flt]
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["Organisation", "Status", "CES location", "Contact", "Email", "LinkedIn", "Subject", "Email body",
                "LinkedIn note"])
    for r in rows:
        sub, body, note = outreach_texts(r, sender, title, booths)
        w.writerow([r.get("Organisation"), outreach_label(r.get("Outreach") or ""), r.get("CES 위치"), r.get("Contact"),
                    r.get("Email"), r.get("LinkedIn"), sub, body, note])
    acts.download_button(T("or_csv"), out.getvalue().encode("utf-8-sig"), "outreach.csv", mime="text/csv",
                         on_click="ignore", key="or_csv")
    if not rows:
        with ui.card("or_none"):
            ui.empty(T("or_none"))
        return
    left, right = st.columns([5, 7], gap="medium")
    cur = ui.picked("or_sel", [r["_id"] for r in rows])
    logos = logos_for([str(r.get("Logo") or "").strip() for r in rows])
    with ui.picks("or", len(rows), left):
        for r in rows:
            name = str(r.get("Organisation") or "")
            body = ui.pick_row(name, " · ".join(b for b in (r.get("Contact"), r.get("CES 위치")) if b), "",
                               ui.avatar(name, "", logos.get(str(r.get("Logo") or "").strip(), ""), company=True),
                               outreach_dot(r.get("Outreach") or ""), r["_id"] == cur)
            ui.tap(f"or_{r['_id']}", body, name, cb_or_pick, (r["_id"],))
    r = next(x for x in rows if x["_id"] == cur)
    sub, body, note = outreach_texts(r, sender, title, booths)
    with ui.card("or_msg", right):
        head = st.container(horizontal=True, horizontal_alignment="distribute", vertical_alignment="center")
        ui.head(r.get("Organisation"), " · ".join(b for b in (r.get("Contact"), r.get("CES 위치")) if b), where=head.container())
        key = f"or_st_{cur}_{r.get('Outreach') or ''}"
        head.selectbox(dir_label("Outreach"), OUTREACH, index=OUTREACH.index(r.get("Outreach") or "")
                       if (r.get("Outreach") or "") in OUTREACH else 0, key=key, format_func=outreach_label,
                       label_visibility="collapsed", width=150, on_change=cb_or_status_box, args=(cur, key),
                       disabled=viewer())
        kind_ = st.segmented_control(T("or_kind"), ["email", "linkedin"], key="or_kind", default="email", required=True,
                                     format_func=lambda o: T("or_" + o), label_visibility="collapsed") or "email"
        if not asking_startups(r):
            st.caption(T("or_no_ask"))
        st.code(f"Subject: {sub}\n\n{body}" if kind_ == "email" else note, language=None, wrap_lines=True)
        acts = st.container(horizontal=True, vertical_alignment="center")
        li = str(r.get("LinkedIn") or "").strip()
        mail = re.search(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", str(r.get("Email") or ""))
        if mail and kind_ == "email":
            acts.link_button(T("or_open_mail"), f"mailto:{mail.group(0)}?subject={quote(sub)}&body={quote(body)}", type="primary")
        if li:
            acts.link_button(T("or_open_li"), li, type="primary" if kind_ == "linkedin" else "secondary")
        if not r.get("Outreach"):
            acts.button(T("or_mark"), key=f"or_mark_{cur}", type="tertiary", on_click=cb_or_status, args=(cur, "Contacted"))


def dir_table(kind: str, base: pd.DataFrame, view: pd.DataFrame, filtered: bool) -> None:
    """Every field of every company in one sheet, for bulk edits."""
    s = ss()
    cfg = {"_id": None}
    for c in dir_cols(kind):
        name_col = c == DIR_NAME[kind]
        if kind == "partner" and c == "Type":
            cfg[c] = st.column_config.SelectboxColumn(dir_label(c), options=[""] + list(HOST_TYPES))
        elif kind == "partner" and c == "Outreach":
            cfg[c] = st.column_config.SelectboxColumn(dir_label(c), options=OUTREACH, format_func=outreach_label)
        elif kind == "startup" and c == "Stage":
            opts = company.STAGES + sorted({v for v in base["Stage"] if v and v not in company.STAGES})
            cfg[c] = st.column_config.SelectboxColumn(dir_label(c), options=opts, format_func=stage_text,
                                                      help=T(DIR_HELP[c]))
        elif c in company.LONG or c == "One-liner":
            cfg[c] = st.column_config.TextColumn(dir_label(c), width="large")
        else:
            cfg[c] = st.column_config.TextColumn(dir_label(c), help=T(DIR_HELP[c]) if c in DIR_HELP else None,
                                                 width="medium" if name_col else None, pinned=True if name_col else None)
    edited = st.data_editor(view.reset_index(drop=True), key=f"dir_{kind}_{s.dir_ver}", num_rows="dynamic",
                            hide_index=True, column_config=cfg, width="stretch", placeholder="",
                            height=min(680, 38 + 35 * (len(view) + 2)))
    merged = pd.concat([base[~base["_id"].isin(view["_id"])], edited], ignore_index=True) if filtered else edited
    before = s.dir_df[kind]
    s.dir_df[kind] = dir_tidy(merged, kind)
    dir_note_renames(kind, before, s.dir_df[kind])


def dir_filter(kind: str) -> tuple[pd.DataFrame, bool]:
    """The list as narrowed by the search box, the field picker and the stage pills (read from their state, so
    the list part of the page can rerun on its own)."""
    s = ss()
    view = s.dir_base[kind]
    tag_col, pcol = ("Tags", "Stage") if kind == "startup" else ("Prefers", "Type")
    ql = str(s.get(f"dir_q_{kind}") or "").strip().lower()
    picked = list(s.get(f"dir_stage_{kind}") or [])
    tags = list(s.get(f"dir_tag_{kind}") or [])
    if ql:
        view = view[pd.Series([any(ql in str(v).lower() for v in r) for r in view.itertuples(index=False)],
                              index=view.index, dtype=bool)]
    if picked:
        view = view[view[pcol].isin(picked)]
    if tags:
        want = {t.lower() for t in tags}
        view = view[view[tag_col].map(lambda v: bool(want & {t.lower() for t in company.tags_of(v)}))]
    return view, bool(ql or picked or tags)


@st.fragment
def dir_browse(kind: str) -> None:
    """The list and the open profile. A click on a company, a profile tab or a typed field reruns only this part
    of the page, so it answers at once; the rest of the page waits for the next full run."""
    keep_widget_state()
    full = ss().pop("_browse_full", False)
    pf_capture()   # what was typed into a profile box since the last run
    view, filtered = dir_filter(kind)
    if view.empty:
        if not full:
            st.rerun()   # the page shows its "nothing matches" box
        return
    left, right = st.columns([5, 7], gap="medium")
    if filtered:
        left.caption(T("dir_filtered", n=len(view), t=len(ss().dir_base[kind])))
    rid = dir_list(kind, view, left)
    dir_profile_panel(kind, rid, right)
    if ss().pop("pf_dirty", False):
        dir_autosave()
    if not full and (ss().get("dir_renames") or ss().get("flash")):
        st.rerun()   # the whole page: programs follow a rename, and a message shows at the top


def companies_page():
    s = ss()
    init_dir()
    dir_pull()
    box = st.container()
    show_flash(box, s.pop("flash", None))
    counts = {k: len(s.dir_df[k]) for k in DIR_FIELDS}
    s.setdefault("dir_kind", "startup")
    s.setdefault("dir_view", "list")
    top = st.container(horizontal=True, horizontal_alignment="distribute", vertical_alignment="center")
    ui.title(T("dir_title"), where=top)
    actions = top.container(horizontal=True, vertical_alignment="center", width="content")
    bar = st.container(horizontal=True, horizontal_alignment="distribute", vertical_alignment="center")
    kind = bar.segmented_control("kind", list(DIR_FIELDS), key="dir_kind", on_change=dir_commit, required=True,
                                 format_func=lambda k: f"{T('dir_' + k + 's')} {counts[k]}",
                                 label_visibility="collapsed") or "startup"
    base = s.dir_base[kind]
    with actions:
        export_box = st.popover(T("dir_export_menu"))
        if not viewer():   # adding, importing and changing fields are for editors
            with st.popover(T("dir_fields"), key="desk_fields"):
                st.text_input(T("dir_new_field_name"), key=f"dir_newf_{kind}", placeholder=T("dir_new_field_ph"))
                st.button(T("dir_add_field"), key=f"dir_addf_{kind}", on_click=cb_dir_field, args=(kind, "add"))
                if s.dir_extra[kind]:
                    st.selectbox(T("dir_remove_field"), s.dir_extra[kind], key=f"dir_delf_{kind}")
                    st.button(T("dir_remove_btn"), key=f"dir_rmf_{kind}", on_click=cb_dir_field, args=(kind, "del"))
            if not base.empty:   # an empty directory shows the import box on the page itself
                with st.popover(T("dir_import"), key="desk_import"):
                    dir_import_box(kind)
            with st.popover(T("dir_add_co"), type="primary"):
                st.text_input(T("dir_add_name"), key=f"dir_new_{kind}", placeholder=T("dir_add_ph"))
                st.button(T("dir_add_go"), key=f"dir_add_{kind}", type="primary", on_click=cb_dir_add, args=(kind,))

    if base.empty:
        with ui.card("dir_empty"):
            ui.head(T("dir_empty_title"), T("dir_empty_body"))
            dir_import_box(kind)
        with export_box:
            st.caption(T("dir_empty_hint"))
        dir_autosave()
        return

    views = ["list", "table", "outreach", "files"] if kind == "partner" else ["list", "table", "files"]
    if s.get("dir_view") not in views:
        s.dir_view = "list"
    where = bar if kind == "partner" else bar.container(key="desk_view", width="content")   # partners have a view for calling them
    mode = where.segmented_control("view", views, key="dir_view", on_change=dir_commit, required=True,
                                 format_func=lambda o: T("dir_view_" + o), label_visibility="collapsed") or "list"
    f1, f2, f3 = st.container(key="dir_find").columns([2.4, 1.3, 1.3], vertical_alignment="center")
    f1.text_input(T("dir_search"), key=f"dir_q_{kind}", on_change=dir_commit, placeholder=T("dir_search_ph"), type="search",
                  label_visibility="collapsed", icon=":material/search:", live="300ms", persist_state="session")
    tag_col = "Tags" if kind == "startup" else "Prefers"
    tag_count = Counter(t for v in base[tag_col] for t in company.tags_of(v))
    tag_opts = [t for t, _ in tag_count.most_common()]
    tk = f"dir_tag_{kind}"
    if tk in s:
        s[tk] = [t for t in (s[tk] or []) if t in tag_opts]
    f2.multiselect(T("dir_tag_filter"), tag_opts, key=tk, on_change=dir_commit, placeholder=T("dir_tag_filter"),
                   label_visibility="collapsed", format_func=lambda t: f"{t} {tag_count[t]}")
    pcol = "Stage" if kind == "startup" else "Type"
    pc = company.stage_counts(base[pcol]) if kind == "startup" else \
        sorted(Counter(base[pcol]).items(), key=lambda kv: (kv[0] == "", kv[0]))
    popts, pcount = [k for k, _ in pc], dict(pc)
    pk = f"dir_stage_{kind}"
    if pk in s:
        s[pk] = [v for v in (s[pk] or []) if v in popts]
    plabel = T("dir_stage_filter" if kind == "startup" else "dir_type_filter")
    f3.multiselect(plabel, popts, key=pk, on_change=dir_commit, placeholder=plabel, label_visibility="collapsed",
                   format_func=lambda o: f"{stage_text(o) if kind == 'startup' else (o or T('pf_type_none'))} {pcount.get(o, 0)}")
    view, filtered = dir_filter(kind)

    with export_box:
        ui.head(T("dir_export"), T("dir_excel_cap"))
        st.download_button(T("dir_export"), dir_excel(), "companies.xlsx", key="dir_xl",
                           mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", on_click="ignore")
        if kind == "startup":
            ui.head(T("dir_booklet"), T("dir_booklet_cap", n=len(view)))
            title = st.text_input(T("dir_booklet_title"), key="dir_bk_title",
                                  placeholder=docgen.tr("booklet", lang()))
            contacts = st.checkbox(T("dir_booklet_contacts"), key="dir_bk_contacts")
            lg_, rows_ = lang(), view

            def booklet_md(rows_=rows_, title=title, contacts=contacts, lg_=lg_) -> str:
                return docgen.company_booklet(rows_.to_dict("records"), lg_, title, contacts=contacts)
            st.download_button(T("dir_booklet"), programs.deferred_hwpx(booklet_md),
                               programs.fname(title or docgen.tr("booklet", lang())), mime=programs.HWPX_MIME,
                               on_click="ignore", key="dir_bk_dl", disabled=view.empty)

    if mode == "files":
        dir_sources(kind)
    elif mode == "outreach":
        dir_outreach(view)
    elif mode == "table":
        dir_table(kind, base, view, filtered)
        if filtered:
            st.caption(T("dir_filtered", n=len(view), t=len(base)))
    elif view.empty:
        with ui.card("dir_none", horizontal_alignment="center"):
            ui.empty(T("dir_no_match"))
            st.button(T("dir_clear"), key=f"dir_clr_{kind}", on_click=cb_dir_clear, args=(kind,))
    else:
        s["_browse_full"] = True
        dir_browse(kind)
    if s.get("dir_renames"):
        dir_apply_renames()
        st.rerun()   # show the note
    dir_autosave()


KEEP_KEYS = {"dir_kind", "day_sel", "lang", "dir_view", "dir_bk_title", "dir_bk_contacts"}
KEEP_PREFIXES = ("pmode_", "dir_mode_", "paste_", "dir_paste_", "map_", "dmap_", "dir_stage_", "dir_tag_")


def keep_widget_state() -> None:
    """Streamlit forgets the value of a widget whose page is not on screen. Re-saving the values at the start of
    every run, also of the parts that rerun alone, keeps choices and half-typed boxes when you hop between pages.
    Good enough for how a screen looks; anything that is saved goes through box() instead."""
    s = ss()
    for k in list(s.keys()):
        if isinstance(k, str) and (k in KEEP_KEYS or k.startswith(KEEP_PREFIXES)):
            try:
                s[k] = s[k]
            except Exception:  # noqa: BLE001
                pass


def page_switched() -> None:
    """Tables are edited on top of a starting copy. When you leave a page, make the edits the new start,
    so nothing typed in a table is lost when you come back."""
    s = ss()
    if "s_df" in s:
        s.days_base, s.s_base, s.h_base = s.days_df, s.s_df, s.h_df
        s.ver = s.get("ver", 0) + 1
    if "dir_df" in s:
        dir_commit()
    s.pf_gen = s.get("pf_gen", 0) + 1     # profile boxes are drawn again from the directory
    programs.on_page_switch()


def local_backup_restore() -> None:
    """Personal mode: bring back the last saved copy from this browser, once per visit."""
    if store() or ss().get("_restored"):
        return
    val = ss().get("bm_local")
    if not isinstance(val, dict):
        return
    ss()._restored = True
    raw = val.get("loaded") or ""
    if not raw:
        return
    try:
        data = json.loads(raw)
        load_project(data)
        init_dir()
        for k, doc in (data.get("directory") or {}).items():
            if k in DIR_FIELDS:
                dir_load_doc(k, doc)
        if data.get("program_docs"):
            ss().local_docs = data["program_docs"]
        ss().flash = ("success", T("restored_local"))
    except Exception:  # noqa: BLE001
        pass


def local_backup_save() -> None:
    """Personal mode: keep a copy of the event and the directory in this browser after every change."""
    if store():
        return
    save = None
    if ss().get("_restored"):
        try:
            doc = project_json()
            h = hashlib.sha1(doc.encode()).hexdigest()
            if h != ss().get("_local_saved"):
                save, ss()._local_saved = doc, h
        except Exception:  # noqa: BLE001
            save = None
    LOCAL(key="bm_local", data={"key": "bizmatch-v1", "save": save}, default=None)


def main():
    programs.begin_run()   # first, before anything is drawn: keeps what was typed right before a click that leaves the page
    pf_capture()           # the same for company profiles
    st.set_page_config(page_title=APP_TITLE, page_icon=str(BRAND / "mark.png"), layout="wide")
    ss()["_run"] = ss().get("_run", 0) + 1   # dir_pull and friends do their work once per run
    keep_widget_state()
    if "lang" not in ss():   # English, unless the link says ?lang=ko
        q = st.query_params.get("lang")
        ss().lang = q if q in LANGS else "en"
    init_state()
    if ss().get("_pf_lang_for") != lang():   # descriptions follow the app's language; the profile switch is for a quick look
        ss()["_pf_lang_for"] = ss()["pf_lang_view"] = lang()
    st.logo(str(BRAND / "logo.png"), size="medium")
    ui.style()
    ss()["_viewer"] = False   # the sign-in boxes are never greyed out
    ready = gate_ready()
    programs.API.update(store=store, me=me, norm=norm, viewer=viewer, dir_rows=dir_rows, dir_name=dir_display_name,
                        dir_update=dir_update, matching_stats=matching_stats, event_choices=event_choices, pages=PAGES,
                        today_events=today_events, open_floor=cb_floor, open_summary=cb_summary,
                        md_safe=md_safe, outreach_label=outreach_label, outreach_dot=outreach_dot, edit_on=edit_on, save_contact=dir_save_contact)
    dir_apply_renames()   # a name typed in a profile right before this run
    PAGES["programs"] = st.Page(programs.page, title=T("nav_programs"), url_path="programs", default=True)
    PAGES["companies"] = st.Page(companies_page, title=T("nav_companies"), url_path="companies")
    PAGES["people"] = st.Page(people.page, title=T("nav_people"), url_path="people")
    PAGES["matching"] = st.Page(matching_page, title=T("nav_matching"), url_path="matching")
    PAGES["onsite"] = st.Page(onsite_page, title=T("nav_onsite"), url_path="onsite")
    nav = st.navigation(list(PAGES.values()), position="top" if ready else "hidden")   # keeps /matching links after login
    to = ss().pop("_to", None)
    if ready and to in PAGES:   # a button that leads to another page
        st.switch_page(PAGES[to])
    if not ready:
        top_bar(False)
        gate()
        footer()
        return
    place_restore(nav)
    install_view_only()
    ss()["_viewer"] = not can_edit()
    if viewer():
        ui.view_style()
    init_dir()
    local_backup_restore()
    here = getattr(nav, "url_path", "") or "home"
    left, ss()._page = ss().get("_page"), here
    if left not in (None, here):
        page_switched()
        if left == "matching":
            autosave()   # a setting typed right before the click that left the page
    db_banner()
    top_bar(True)
    try:
        nav.run()
    except Exception as e:  # noqa: BLE001
        trouble(e)
    place_save(nav)
    if ss().pop("pf_dirty", False):
        dir_autosave()
    footer()
    local_backup_save()


def trouble(e: Exception) -> None:
    """A page that could not be drawn: what that means for the person, and a way on, instead of a wall of code."""
    logging.getLogger("cohort").error("page %s", ss().get("_page"), exc_info=e)
    with ui.card("trouble"):
        ui.head(T("trouble"), T("trouble_d"))
        st.button(T("trouble_go"), key="trouble_go", type="primary", on_click=cb_fresh)
        with st.expander(T("trouble_more")):
            st.code("".join(traceback.format_exception(e)[-6:]), language=None)


def cb_fresh():
    """Read the open event and the lists from the database again."""
    for k in ("event_id", "result", "pending_reload", "go", "before", "made", "dir_df", "dir_base"):
        ss().pop(k, None)


def show_flash(box, flash) -> None:
    """Confirmations slide in as a small toast and leave by themselves; anything to read or act on stays."""
    if not flash:
        return
    kind, msg = flash
    if kind == "success":
        st.toast(msg)
    else:
        getattr(box, kind)(msg)


def footer():
    """A quiet last line: where the data is kept (and the backup), and signing out. Nothing before the app opens."""
    if not ("dir_df" in ss() and ss().get("_page")):
        return
    with st.container(key="foot", horizontal=True, horizontal_alignment="center", vertical_alignment="center", gap="medium"):
        data_popover()
        if auth_on():
            st.button(T("logout"), key="foot_logout", on_click=st.logout, type="tertiary")


DOC_KINDS = ("program", "intake", "report", "settings", "people")


def backup_maker():
    """The full backup, built when the download is clicked. That runs on another thread, so what it needs is
    taken now, as references (the tables are never changed in place, so they stay as they are)."""
    base, S = project_dict(), store()
    dfs = {k: (ss().dir_df[k], list(ss().dir_extra.get(k, []))) for k in DIR_FIELDS} if "dir_df" in ss() else {}
    local_docs = ss().get("local_docs")

    def make() -> bytes:
        d = json.loads(json.dumps(base, default=str))
        if dfs:
            d["directory"] = {k: json.loads(json.dumps({"fields": f, "rows": df.to_dict("records")}, default=str))
                              for k, (df, f) in dfs.items()}
        if local_docs:
            d["program_docs"] = local_docs
        if S:   # team workspace: the directory and the program documents live in the database
            for kind in DIR_FIELDS:
                try:
                    row = S.get_dir(kind)
                    if row:
                        d.setdefault("directory", {})[kind] = json.loads(row["data"])
                except Exception:  # noqa: BLE001
                    pass
            docs = {}
            for kind in DOC_KINDS:
                try:
                    rows = S.doc_list(kind, None, True)
                except Exception:  # noqa: BLE001
                    rows = []
                for r in rows:
                    try:
                        data = json.loads(r.get("data") or "{}")
                    except Exception:  # noqa: BLE001
                        continue
                    docs[f"{kind}|{r['id']}"] = {"data": data, "version": 0, "parent": r.get("parent") or "",
                                                 "name": r.get("name") or "", "updated_at": _time.time(),
                                                 "updated_by": r.get("updated_by") or "", "archived": False}
            d["program_docs"] = docs
        return json.dumps(d, ensure_ascii=False, indent=1, default=str).encode("utf-8")
    return make


def data_popover():
    team = bool(store())
    down = not team and bool(_secret("database", "url"))
    with st.popover(T("data_btn"), type="tertiary"):
        if down:
            st.error(T("db_down", e=ss().get("db_error", "")))
        ui.head(T("data_team" if team else "data_local"), T("data_team_cap" if team else "data_local_cap"))
        st.caption(T("data_counts", s=len(ss().dir_df["startup"]), p=len(ss().dir_df["partner"]))
                   + (" · " + T("ws_user", who=me()) if team else ""))
        st.download_button(T("data_backup"), backup_maker(), f"cohort_backup_{date.today():%Y%m%d}.json",
                           mime="application/json", on_click="ignore", key="data_dl", help=T("data_backup_cap"))
        if not team:
            st.file_uploader(T("data_restore"), type=["json"], key="up_backup", on_change=cb_project,
                             args=("up_backup",), help=T("data_restore_cap"), max_upload_size=ui.MAX_UPLOAD)


# --------------------------------------------------------------------------------------
# On site: every table of the running slot on a phone (custom component in ./onsite)
# --------------------------------------------------------------------------------------
# The screen sends small steps ("this pair did not come", "put her in") rather than its whole state. Each step is
# done here on the newest schedule, saved, and only then confirmed back to the phone.

def onsite_program(eid: str, startup: str = "") -> str | None:
    """The program this event is linked to (the one that has the startup, when several are)."""
    hits = [p for p in programs.Docs().list("program", with_data=True) if eid in (p["data"].get("events") or [])]
    mine = [p for p in hits if norm(startup) in {norm(n) for n in p["data"].get("startups") or []}]
    return (mine or hits or [{"id": None}])[0]["id"]


def onsite_outcome(eid: str, op: dict, cfg: EventConfig) -> str | None:
    """Add or take back one line of the program's outcome log. Returns why when it could not."""
    docs, (startup, host) = programs.Docs(), op["mid"].split("|", 1)
    pid = onsite_program(eid, startup)
    if not pid:
        return "noprog"
    for _ in range(4):   # somebody may be saving the same program right now: read again and retry
        d, v, _m = docs.get("program", pid)
        if not d:
            return "noprog"
        outs = d.get("outcomes") or []
        same = [o for o in outs if norm(o.get("startup")) == norm(startup) and norm(o.get("partner")) == norm(host)
                and o.get("type") == op["type"]]
        if bool(op.get("on")) == bool(same):
            return None
        if op.get("on"):
            outs = outs + [{"id": programs.new_id("o"), "date": now_for(cfg).date().isoformat(), "startup": startup,
                            "partner": host, "type": op["type"], "amount": None, "note": ""}]
        elif any(o.get("note") or o.get("amount") for o in same):
            return "keep"
        else:
            outs = [o for o in outs if o not in same]
        d["outcomes"] = outs
        if docs.put("program", pid, d, v, name=d.get("name", "")) is not None:
            return None
    return "gone"


def day_word(labels: list[str], day: int) -> str:
    """How to write a day in a cell so that it reads back as that day, whatever the days are called."""
    for w in (labels[day], f"Day {day + 1}", str(day + 1)):
        try:
            if parse_blocked(f"{w} 10:00-11:00", labels) == ((day, 600, 660),):
                return w
        except ValueError:
            pass
    return labels[day]


def away_cells(row, cfg: EventConfig, day: int, frm: float | None, off: bool) -> dict:
    """The cells of a company that change when it cannot come on a day (frm None) or from a time of that day on, or when
    that is taken back (off False)."""
    if frm is None:
        days = set(parse_days(row.get("Days"), cfg.labels))
        days = days - {day} if off else days | {day}
        return {"Days": "" if len(days) == len(cfg.days) else ", ".join(day_word(cfg.labels, d) for d in sorted(days)) or "Not here"}
    mark = f"{day_word(cfg.labels, day)} {fmt(int(frm))}-{fmt(math.ceil(cfg.end))}"
    rest = [x for x in split_list(row.get("Blocked Times")) if x != mark]
    return {"Blocked Times": "; ".join(rest + [mark] if off else rest)}


def onsite_away(r: dict, cfg: EventConfig, side: str, name: str, day: int, frm: float | None, off: bool) -> None:
    """What a company said on the floor also goes into the event's lists, so that a new schedule respects it."""
    s, key = ss(), "s_df" if side == "s" else "h_df"
    same = r.get("hash") == frames_hash(cfg, s.s_df, s.h_df)

    def edit(df: pd.DataFrame) -> pd.DataFrame:
        df = df.copy()
        for i in [i for i, n in df["Name"].items() if str(n or "").strip() == name]:
            for c, v in away_cells(df.loc[i], cfg, day, frm, off).items():
                df[c] = df[c].astype(object)
                df.at[i, c] = v
        return df
    r[key], s[key] = edit(r[key]), edit(s[key])
    s["s_base" if side == "s" else "h_base"] = s[key]
    s.ver, s.floor_lists = s.ver + 1, True
    if same:   # still the schedule of these lists: nothing to warn about
        r["hash"] = frames_hash(cfg, s.s_df, s.h_df)


def onsite_edit(r: dict, op: dict, cfg: EventConfig, slots: list[Slot]) -> tuple[str, str] | None:
    """One change from the floor, all of it or nothing: meetings taken out, moved or put in, statuses, who cannot come.
    Returns (why, name) when the schedule has moved on meanwhile and the change does not fit any more."""
    def mid(m: dict) -> str:
        return f"{m['startup']}|{m['host']}"

    rounds, here = {x.k: x for x in slots}, {mid(m): m for m in r["meetings"]}
    out, add = dict(op.get("del") or []), op.get("add") or []
    sits = {i: (m["k"], m["table"]) for i, m in here.items()}
    sent_before = bool(out or add) and all(sits.get(a[0]) == (a[1], a[2]) for a in add) and \
        not any(i in here for i in out if i not in {a[0] for a in add})   # the answer to an earlier send got lost on the way
    if not sent_before:
        if any((here.get(i) or {}).get("k") != k for i, k in out.items()):
            return "gone", ""
        if any(ss().statuses.get(i) == "Done" for i in out):   # it took place after all: somebody marked it on another device
            return "done", ""
        rest = [m for i, m in here.items() if i not in out]
        polish = [p for p in r.get("polish", []) if [p["startup"], p["k"]] not in (op.get("polDel") or [])]
        for i, k, table, lock in add:
            if k not in rounds:
                return "gone", ""
            startup, host = i.split("|", 1)
            for x in rest:
                if mid(x) == i or (x["k"] == k and (x["startup"] == startup or x["host"] == host or x["table"] == table)):
                    who = startup if x["startup"] == startup else host if x["host"] == host else ""
                    return ("taken", who) if who else ("full", str(table))
            if any(p["k"] == k and p["startup"] == startup for p in polish):
                return "taken", startup
            z = rounds[k]
            rest.append(asdict(Meeting(z.day, k, z.start, z.end, startup, host, int(table), bool(lock))))
        for startup, k in op.get("polAdd") or []:
            if k in rounds:
                polish.append(asdict(Polish(rounds[k].day, k, rounds[k].start, rounds[k].end, startup)))
        r["meetings"], r["polish"] = rest, [asdict(p) for p in number_polish([Polish(**p) for p in polish])]
        for side, name, day, frm, off in op.get("off") or []:
            onsite_away(r, cfg, side, name, int(day), frm, bool(off))
    park = op.get("park") or []
    leave = {p[0] for p in park} | {a[0] for a in add} | set(op.get("unpark") or [])
    r["parked"] = [m for m in r.get("parked", []) if mid(m) not in leave] + [   # it remembers the seat it had
        asdict(Meeting(int(day), -1, start, end, *i.split("|", 1), int(table))) for i, day, start, end, table in park]
    for kind, held, ok in (("st", ss().statuses, STATUSES), ("ab", ss().absent, ("s", "h", "b"))):
        for i, v in (op.get(kind) or {}).items():
            if v in ok:
                held[i] = v
            else:
                held.pop(i, None)
    return None


def onsite_apply(r: dict, cfg: EventConfig, slots, val) -> bool:
    """Do the steps the phone sent that are not done yet. True when the schedule may have changed."""
    done, refused, moved = ss().setdefault("on_done", []), ss().setdefault("on_refused", []), False
    batch = ss().on_batch = []   # the changes to the schedule in this run, see floor_again
    for op in (val or {}).get("ops", []) if isinstance(val, dict) else []:
        if op.get("id") in done or op.get("ev") != str(ss().get("event_id") or "current"):
            continue
        done.append(op["id"])
        if viewer():
            continue
        if op["t"] == "outcome":
            bad = onsite_outcome(op["ev"], op, cfg)
            bad = bad and (bad, "")
        else:
            if op.get("del") and not batch:
                pull_marks()   # a meeting it takes out may have taken place: another device knows, and this one hears of it every 10 s
            bad, moved = onsite_edit(r, op, cfg, slots), True
            batch.append(op["id"])
        if bad:
            refused.append([op["id"], *bad])   # the screen takes it back and says why
    del done[:-400], refused[:-100]
    if moved:
        r["meetings"].sort(key=lambda m: (m["k"], m["table"]))
        r["version"] = f"py-{int(_time.time() * 1000)}"
    return moved


def onsite_rules(r: dict, startups, hosts) -> list:
    """Per startup: the partners it may not meet and those that look for its kind, as numbers. Kept with the schedule,
    because comparing every pair takes longer than everything else on the page."""
    if r.get("_rules", [None])[0] != r.get("hash"):
        r["_rules"] = [r.get("hash"), [([i for i, h in enumerate(hosts) if not compatible(x, h)],
                                        [i for i, h in enumerate(hosts) if prefers(h, x)]) for x in startups]]
    return r["_rules"][1]


def onsite_payload(cfg, slots, startups, hosts, r) -> dict:
    """The whole event for the floor, every day of it, so searching and changing work without asking the server again.
    Companies and rounds are numbers in the lists: with 840 meetings that keeps it small enough to send on every press."""
    S, H = [x.name for x in startups], [x.name for x in hosts]
    si, hi = {n: i for i, n in enumerate(S)}, {n: i for i, n in enumerate(H)}
    ms, pk = r["meetings"], r.get("parked", [])
    pol = [p for p in r.get("polish", []) if p["startup"] in si]
    for m in ms + pk:   # a company taken off the list after the schedule was made
        for names, at, n in ((S, si, m["startup"]), (H, hi, m["host"])):
            if n not in at:
                at[n] = len(names)
                names.append(n)

    def open_rounds(x) -> str:
        return "".join("01"[x.available(z)] for z in slots)
    gone = {"av": "0" * len(slots)}
    return {
        "tables": cfg.tables, "tz": cfg.tz, "lang": lang(), "names": {"table": (cfg.names or {}).get("table") or T("nm_table")},
        "days": [{"title": day_text(cfg, d), "short": day_text(cfg, d, True), "date": str(cfg.day_date(d) or "")}
                 for d in range(len(cfg.days))],
        "slots": [[z.day, z.start, z.end] for z in slots],
        "startups": [{"name": x.name, "who": x.presenter, "tags": x.domain_text, "pri": x.priority, "max": x.max_m,
                      "av": open_rounds(x), "no": no, "pref": pref}
                     for x, (no, pref) in zip(startups, onsite_rules(r, startups, hosts))]
        + [{"name": n, "no": [], "pref": [], **gone} for n in S[len(startups):]],
        "hosts": [{"name": h.name, "who": h.contact, "kind": h.kind, "max": h.max_m, "av": open_rounds(h),
                   "only": h.only_text, "prefer": h.prefer_text} for h in hosts] + [{"name": n, **gone} for n in H[len(hosts):]],
        "meetings": [[si[m["startup"]], hi[m["host"]], m["k"], m["table"], int(bool(m.get("lock")))] for m in ms],
        "parked": [[si[m["startup"]], hi[m["host"]], m["day"], m["start"], m["end"], m["table"]] for m in pk],
        "polish": [[si[p["startup"]], p["k"]] for p in pol],
        "statuses": dict(ss().statuses), "absent": dict(ss().absent),
        "born": r.get("born") or 0,   # which schedule this is: a change made to an earlier one cannot be undone on it
        "contacts": meeting_contacts(startups, hosts), "eventName": cfg.name, "sender": me() if me() != "someone" else "",
    }


def onsite_ask(val) -> bool:
    """What the phone asked for besides changes: another event, or the edit mode. True when the page has to start over."""
    ask = val.get("ask") if isinstance(val, dict) else None
    if not ask or ask.get("n") == ss().get("_on_ask"):
        return False
    ss()._on_ask = ask.get("n")
    if ask.get("do") == "edit" and not edit_passcode():
        cb_edit_start()
    elif ask.get("do") == "event" and ask.get("id") != ss().get("event_id"):
        open_event(ask["id"])
    elif ask.get("do") == "door" and "/" in str(ask.get("id")):
        programs.cb_door(*ask["id"].split("/", 1))
        ss()["_to"] = "programs"
    else:
        return False
    return True


def today_doors() -> list[list]:
    """Side events today: [program/event, name, start], for the way to their guest check-in."""
    return [[f"{p['id']}/{k}", ev.get("name") or "", programs.sides.start_text(ev)] for p in programs.Docs().list("program", with_data=True)
            for k, ev in programs.sides.on_day(p["data"], programs.today())]


def onsite_page():
    """The show floor on a phone: who sits at which table now, marking it done or a no-show, who steps in, who cannot
    come any more and who has to hear about it. The screen itself is in onsite/, and fills the window."""
    val = ss().get("onsite")
    if store() and onsite_ask(val):
        st.rerun()   # the bar at the top is drawn already
    ensure_event(floor=True)
    flash = ss().pop("flash", None)
    if flash:
        st.toast(flash[1])
    S, r = store(), ss().result
    names = event_names(S.list_events()) if S else {}
    ready = bool(r and r.get("meetings"))
    if ready:
        cfg = EventConfig(**r["cfg"])
        slots = build_slots(cfg)
        moved = onsite_apply(r, cfg, slots, val)
        startups, _ = parse_parties(r["s_df"], "startup", cfg.labels)
        hosts, _ = parse_parties(r["h_df"], "host", cfg.labels)
        if moved:
            r["issues"] = validate(cfg, slots, startups, hosts, [Meeting(**m) for m in r["meetings"]],
                                   r.get("packing", "soft"), [Polish(**p) for p in r.get("polish", [])])
    if S:
        autosave(settings=False)   # before the screen is drawn, so what it shows as saved is saved
    if ready:
        if ss().get("flash"):
            st.rerun()
        eid = str(ss().get("event_id") or "current")
        pid = onsite_program(eid)
        prog = (programs.Docs().get("program", pid)[0] or {}) if pid else {}
        with st.container(key="floor"):
            ONSITE(data={**onsite_payload(cfg, slots, startups, hosts, r), "ev": eid, "linked": bool(pid), "ro": viewer(),
                         "drill": ss().get("_drill"), "doors": today_doors(),
                         "canEdit": bool(S) and not edit_passcode(), "events": list(names.items()) if len(names) > 1 else [],
                         "done": list(ss().get("on_done", [])), "refused": list(ss().get("on_refused", [])),
                         "types": [[k, v[1] if lang() == "ko" else v[0]] for k, v in programs.OUTCOMES.items()],
                         "outs": [[f"{o.get('startup')}|{o.get('partner')}", o.get("type")] for o in prog.get("outcomes") or []]},
                   key="onsite", default=None)
    else:
        ui.title(T("nav_onsite"))
        if len(names) > 1 and ss().get("event_id") in names:
            ss().ev_pick = ss().event_id
            st.selectbox(T("on_pick"), list(names), format_func=lambda i: names.get(i, "?"), key="ev_pick", on_change=cb_pick)
        with ui.card("no_floor", horizontal_alignment="center"):
            ui.empty(T("gen_first"), T("on_first"))
            if st.button(T("on_open")):
                st.switch_page(PAGES["matching"])
    if S:
        live_sync()


@st.cache_data(show_spinner=False, max_entries=60)
def event_brief(eid: str, version: int) -> tuple:
    """(time zone, dates, has a schedule, {date: (meetings, first start)}) of a shared event, read once per saved version."""
    row = store().get(eid) or {}
    d = json.loads(row.get("data") or "{}")
    res = d.get("result") or {}
    tz = (d.get("config") or {}).get("tz") or "UTC"
    days, by_day = [str(x.get("date") or "")[:10] for x in (res.get("cfg") or d).get("days") or []], {}
    for m in res.get("meetings") or []:
        if 0 <= m["day"] < len(days) and days[m["day"]]:
            n, first = by_day.get(days[m["day"]], (0, m["start"]))
            by_day[days[m["day"]]] = (n + 1, min(first, m["start"]))
    return tz, tuple(sorted(str(x["date"])[:10] for x in d.get("days") or [] if x.get("date"))), bool(res.get("meetings")), by_day


def event_today(e: dict) -> bool:
    tz, dates, _made, _by_day = event_brief(e["id"], e["version"])
    return now_for(EventConfig(tz=tz)).date().isoformat() in dates


def event_order(evs: list) -> list[str]:
    """Shared events, the one most likely wanted first: with a schedule, then on today, then the next to come, then linked
    to a program before a trial, then the one saved last."""
    linked = {e for p in programs.Docs().list("program", with_data=True) for e in p["data"].get("events") or []}

    def rank(i: int) -> tuple:
        tz, dates, made, _by_day = event_brief(evs[i]["id"], evs[i]["version"])
        today = now_for(EventConfig(tz=tz)).date().isoformat()
        ahead = next((d for d in dates if d >= today), "")
        return not made, 0 if ahead == today else 1 if ahead else 2, evs[i]["id"] not in linked, ahead, i
    return [evs[i]["id"] for i in sorted(range(len(evs)), key=rank)]


def ensure_event(floor: bool = False) -> None:
    """Open the shared event, again if somebody else changed it. The first one of a visit is the one used last on this
    kind of device; on the floor an event of today comes before it."""
    S = store()
    if S:
        pend = ss().pop("pending_reload", None)
        if pend and ss().get("event_id"):
            open_event(ss().event_id)
            msg = T("ws_conflict" if pend[0] == "conflict" else "ws_remote", who=pend[1] or "?")
            if pend[0] == "conflict":
                ss().flash = ("warning", msg)
            elif pend[0] == "merged":
                st.toast(T("ws_merged"))
            elif pend[0] == "remote" and pend[1] != me():
                st.toast(msg)
        if not ss().get("event_id"):
            evs = S.list_events()
            want = ss().pop("ev_want", None)
            if evs:
                ids, today = event_order(evs), {e["id"] for e in evs if event_today(e)}
                if want not in ids or (floor and ids[0] in today and want not in today):
                    want = ids[0]
                open_event(want)
            else:
                set_frames(*sample_frames())
                ss().result = None
                clear_marks()
                d = project_dict(live=False)
                eid, _ = S.create(d["config"]["name"], canon(d), me())
                open_event(eid)


def matching_page():
    S = store()
    ensure_event()
    if ss().get("go"):
        catch_up()
    workspace_bar()
    box = st.container()   # a fixed slot, so a message never moves the tabs (moving them resets the open tab)
    show_flash(box, ss().pop("flash", None))
    t1, t2, t3, t4 = st.tabs([T("tab1"), T("tab2"), T("tab3"), T("tab4")], default=T(ss().get("tab_first", "tab1")),
                             key=f"ev_tabs_{ss().get('tab_n', 0)}")
    with t1:
        setup_tab()
    with t2:
        generate_tab()
    with t3:
        results_tab()
    with t4:
        summary_tab()
    if S:
        autosave()
        live_sync()


if __name__ == "__main__":
    main()
