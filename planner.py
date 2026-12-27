"""A schedule for a big event in a few seconds, in steps that are each small:

lessons() when each startup has its pitch polishing, if there is any
settle()  when every partner sits at a table: within its hours and limit, in one piece, and evenly spread
fill()    who comes to each seat: as evenly as the event allows, the partners' wishes next

The last two start from a quick first plan and then make small changes for as long as something gets better. In a small
event, where one seat more or less counts, exact() then looks for the best schedule there is.

Everything is given and returned as numbers: startup s, partner h, round k. app.py turns people and times into these and
checks the result once more (validate). With `old`, the meetings of the schedule before, only what has to change does.
"""
from __future__ import annotations

import math
import random
import time
from collections import defaultdict
from dataclasses import dataclass, field, replace

from ortools.sat.python import cp_model

BASE = 10_000                    # a seat that is used
COVER = 60_000                   # a partner's first meeting: nobody should come for nothing
LESSON = 60_000                  # a pitch polishing session
EVEN_S, EVEN_H = 500, 200        # what an uneven share costs (squared), for startups and for partners
WISH = 3_000                     # a partner meets a startup from a field it asked for
KEEP, STAY = 4_000, 4_000        # with a schedule to go by: a meeting stays where it was; the partner stays at its time
GAP = 12_000                     # a hole in a partner's day although it should be in one piece
SMALL = 20_000                   # choices up to which exact() is worth its time
MANY = 10 ** 9


@dataclass
class Event:
    """What the plan has to respect. Lists go by startup [s], partner [h] and round [k]."""
    av_s: list                                      # [s][k] the startup is there and free
    av_h: list                                      # [h][k]
    ok: list                                        # [s][h] the two may meet
    wish: list                                      # [s][h] the partner asked for this startup's field
    day: list                                       # [k] -> day
    tables: int
    cap_s: list                                     # [s] most meetings, or MANY
    cap_h: list
    weight: list                                    # [s] share of a priority startup; 1.0 for the others
    packing: str = "block"                          # front: from its first round on; block: in one piece; soft: gaps if need be
    even_h: bool = True                             # partners get even shares too
    early: bool = True
    fixed: list = field(default_factory=list)       # [(s, h, k)] stay whatever the rules say
    old: list = field(default_factory=list)         # [(s, h, k)] stay if nothing speaks against it
    polish: dict = field(default_factory=dict)      # {(s, day): [k]} pitch polishing: in one of these rounds, and no meeting then
    coaches: int = 1                                # sessions at the same time
    fixed_polish: list = field(default_factory=list)    # [(s, k)]
    old_polish: list = field(default_factory=list)


def shares(total: int, top: list, weight: list) -> list:
    """An even share of `total` for everybody, never more than top[i]; what somebody cannot take goes to the others."""
    lo, hi = 0.0, float(max(top, default=0)) + 1
    for _ in range(50):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if sum(min(t, mid * w) for t, w in zip(top, weight)) < total else (lo, mid)
    return [min(t, hi * w) for t, w in zip(top, weight)]


def step(share: float, j: int, cost: int) -> int:
    """What the j-th meeting is worth: a lot below the even share, less than nothing far above it."""
    return int(max(-0.8 * BASE, 2 * cost * (share - j + 0.5)))


def longest(places: list) -> tuple:
    """The longest unbroken piece: [2, 3, 4, 8] -> (2, 4)."""
    pieces, a = [], places[0]
    for i, j in zip(places, places[1:] + [None]):
        if j != i + 1:
            pieces.append((a, i))
            a = j
    return max(pieces, key=lambda x: x[1] - x[0])


class Plan:
    """The event, prepared once: who can sit where, how much everybody can get, and their even shares."""

    def __init__(self, ev: Event, shut: set = frozenset()):
        S, H, K = range(len(ev.av_s)), range(len(ev.av_h)), range(len(ev.day))
        self.ev, self.S, self.H, self.K = ev, S, H, K
        self.fixed = {(h, k): s for s, h, k in ev.fixed}
        pair, busy = {(s, h) for s, h, _ in ev.fixed}, {(s, k) for s, _, k in ev.fixed}
        first = {}
        self.idx = [k - first.setdefault(ev.day[k], k) for k in K]                            # the round's place in its day
        who = [[s for s in S if ev.ok[s][h] or (s, h) in pair] for h in H]
        self.lot = {(h, k): [s for s in who[h] if ev.av_s[s][k]] for h in H for k in K if ev.av_h[h][k] and (h, k) not in shut}
        self.lot = {e: l for e, l in self.lot.items() if l or e in self.fixed} | {e: [s] for e, s in self.fixed.items() if e not in self.lot}
        self.at_k = [[h for h in H if (h, k) in self.lot] for k in K]                         # who could sit down in this round
        there = [sum(ev.av_s[s][k] or (s, k) in busy for s in S) for k in K]
        self.room = [max(sum(j == k for _, j in self.fixed), min(ev.tables, there[k], len(self.at_k[k]))) for k in K]    # tables that can be used
        self.on, self.pos = defaultdict(list), {}                                             # a partner's rounds on a day, in order
        for h, k in sorted(self.lot, key=lambda e: e[1]):
            self.pos[h, k] = len(self.on[h, ev.day[k]])
            self.on[h, ev.day[k]].append(k)
        self.most = {(h, d): max(sum(any(ev.av_s[s][k] for k in l) for s in who[h]), sum((h, k) in self.fixed for k in l))
                     for (h, d), l in self.on.items()}                                        # different startups it can meet that day
        self.top_s = [max(sum(x == s for x, _ in busy), min(sum(ev.ok[s][h] or (s, h) in pair for h in H), ev.cap_s[s],
                                                            sum((ev.av_s[s][k] and bool(self.at_k[k])) or (s, k) in busy for k in K))) for s in S]
        self.top_h = [max(sum(x == h for _, x in pair), min(len(who[h]), sum(h in l for l in self.at_k), ev.cap_h[h])) for h in H]
        self.share_h = shares(min(sum(self.room), sum(self.top_s)), self.top_h, [1.0] * len(H))


def lessons(ev: Event) -> dict:
    """{(s, day): k}: pitch polishing for as many as the coaches can take, best while there are more startups than seats."""
    at, who = {(s, ev.day[k]): k for s, k in ev.fixed_polish}, defaultdict(set)
    for e, k in at.items():
        who[k].add(e)
    spare = [sum(a[k] for a in ev.av_s) - min(ev.tables, sum(a[k] for a in ev.av_h)) for k in range(len(ev.day))]
    was = {(s, ev.day[k]): k for s, k in ev.old_polish}

    def put(e: tuple, seen: set) -> bool:
        for k in sorted(set(ev.polish[e]) - seen, key=lambda k: (len(who[k]) >= ev.coaches, k != was.get(e), len(who[k]) >= spare[k], len(who[k]), k)):
            seen.add(k)
            for other in [None] if len(who[k]) < ev.coaches else sorted(who[k]):
                if other is None or (other in ev.polish and at[other] == k and (other[0], k) not in ev.fixed_polish and put(other, seen)):
                    if e in at:
                        who[at[e]].discard(e)
                    at[e] = k
                    who[k].add(e)
                    return True
        return False

    for e in sorted(ev.polish, key=lambda e: (e not in was, len(ev.polish[e]), e)):
        if e not in at:
            put(e, set())
    return at


def rough(p: Plan) -> set:
    """A first seat plan, day by day: whoever has the least time left for its share sits down first and stays until it is through."""
    ev, out, had = p.ev, set(), [0] * len(p.H)
    days = sorted(set(ev.day))
    for n, d in enumerate(days):
        today, want = {h: l for (h, x), l in p.on.items() if x == d}, {}
        for h, l in today.items():
            left = min(p.share_h[h], p.top_h[h]) - had[h]
            if left > 0:
                want[h] = min(len(l), p.most[h, d], math.ceil(left / sum((h, e) in p.on for e in days[n:])))
        sits, seen = [], set()
        for k in (k for k in p.K if ev.day[k] == d):
            stay = [h for h in sits if (h, k) in p.lot and want[h] > 0]
            come = sorted((h for h in want if h not in seen and (h, k) in p.lot and (ev.packing != "front" or k == today[h][0])),
                          key=lambda h: (sum(x >= k for x in today[h]) - want[h], had[h] - p.share_h[h], h))
            for h in (stay + come)[:p.room[k]]:
                out.add((h, k))
                had[h] += 1
                want[h] -= 1
                if h not in seen:
                    seen.add(h)
                    sits.append(h)
            sits = [h for h in sits if (h, k) in out or (h, k) not in p.lot]       # who got up does not come back that day
    return out


def settle(p: Plan, first: set, seconds: float, rnd: random.Random) -> set:
    """{(h, k)}: which partner has a table in which round. Moves the ends of the partners' blocks until the tables are
    full and the shares even; early on also a change for the worse is allowed, so that it does not get stuck."""
    ev, front = p.ev, p.ev.packing == "front"
    block, n, who = {}, [0] * len(p.H), [set() for _ in p.K]
    for h, k in p.fixed:
        n[h] += 1
        who[k].add(h)
    for (h, d), l in p.on.items():                     # what stays, else the longest piece of the first plan, as far as there is room
        held = [i for i, k in enumerate(l) if (h, k) in p.fixed]
        runs = held or [i for i, k in enumerate(l) if (h, k) in first]
        if not runs:
            continue
        a, b = (held[0], held[-1]) if held else longest(runs)
        for i in range(a, b + 1):
            if h in who[l[i]]:
                continue
            if len(who[l[i]]) < p.room[l[i]] and n[h] < p.top_h[h]:
                n[h] += 1
                who[l[i]].add(h)
            elif not held:
                b = i - 1
                break
        if b >= a:
            block[h, d] = [a, b]
    was = {(h, k) for _, h, k in ev.old}
    worth = [[0] + [BASE + (step(p.share_h[h], j, EVEN_H) if ev.even_h else 0) + (COVER if j == 1 else 0) for j in range(1, len(p.K) + 2)] for h in p.H]
    place = {(h, k): (-p.idx[k] if ev.early else 0) + (STAY if (h, k) in was else 0) for h, k in p.lot}    # early rounds; the times it had

    def can_add(h: int, k: int) -> bool:
        b, i = block.get((h, ev.day[k])), p.pos[h, k]
        if n[h] >= p.top_h[h]:
            return False
        if b is None:
            return i == 0 or not front
        return i in (b[0] - 1, b[1] + 1) and b[1] - b[0] + 1 < p.most[h, ev.day[k]]

    def can_drop(h: int, k: int) -> bool:
        b, i = block[h, ev.day[k]], p.pos[h, k]
        return (h, k) not in p.fixed and (i == b[1] or (i == b[0] and not front))

    def add(h: int, k: int) -> None:
        i = p.pos[h, k]
        b = block.setdefault((h, ev.day[k]), [i, i])
        b[0], b[1] = min(b[0], i), max(b[1], i)
        n[h] += 1
        who[k].add(h)

    def drop(h: int, k: int) -> None:
        e = h, ev.day[k]
        if block[e][0] == block[e][1]:
            del block[e]
        elif p.pos[h, k] == block[e][1]:
            block[e][1] -= 1
        else:
            block[e][0] += 1
        n[h] -= 1
        who[k].discard(h)

    rounds = [k for k in p.K if p.at_k[k]]
    t0, heat, c = time.time(), 3000.0, 0

    def fine(gain: float) -> bool:
        return gain >= 0 or rnd.random() < math.exp(gain / heat)

    while rounds:
        c += 1
        if c % 512 == 0:
            u = (time.time() - t0) / seconds
            if u >= 1:
                break
            heat = 3000.0 * 0.004 ** u
        k = rnd.choice(rounds)
        h, d = rnd.choice(p.at_k[k]), ev.day[k]
        if h in who[k]:
            l, (a, b) = p.on[h, d], block[h, d]
            if c % 8 == 0:                             # another partner takes over the whole block
                ks, o = l[a:b + 1], rnd.choice(p.at_k[k])
                if o == h or (o, d) in block or n[o] + len(ks) > p.top_h[o] or len(ks) > p.most[o, d] or any((h, j) in p.fixed or (o, j) not in p.lot for j in ks) \
                        or p.pos[o, ks[-1]] - p.pos[o, ks[0]] != len(ks) - 1 or (front and p.pos[o, ks[0]]):
                    continue
                if fine(sum(worth[o][n[o] + 1:n[o] + len(ks) + 1]) - sum(worth[h][n[h] - len(ks) + 1:n[h] + 1]) + sum(place[o, j] - place[h, j] for j in ks)):
                    for j in reversed(ks):
                        drop(h, j)
                    for j in ks:
                        add(o, j)
            elif not front and can_drop(h, k):         # its block moves by one round
                i = b + 1 if p.pos[h, k] == a else a - 1
                if 0 <= i < len(l) and len(who[l[i]]) < p.room[l[i]] and fine(place[h, l[i]] - place[h, k]):
                    drop(h, k)
                    add(h, l[i])
        elif can_add(h, k):
            if len(who[k]) < p.room[k]:
                if worth[h][n[h] + 1] + place[h, k] > 0:
                    add(h, k)
                continue
            o = rnd.choice(tuple(who[k]))              # one partner stops earlier, another one gets the seat
            if can_drop(o, k) and fine(worth[h][n[h] + 1] - worth[o][n[o]] + place[h, k] - place[o, k]):
                drop(o, k)
                add(h, k)
    if ev.packing == "soft":                           # a partner may come back later if a table would stay empty
        for k in rounds:
            for h in sorted((h for h in p.at_k[k] if h not in who[k]), key=lambda h: n[h] - p.share_h[h]):
                if len(who[k]) < p.room[k] and n[h] < p.top_h[h]:
                    who[k].add(h)
                    n[h] += 1
    return {(h, k) for k in p.K for h in who[k]}


def fill(p: Plan, seats: set, until: float, rnd: random.Random) -> list:
    """[(s, h, k)]: a startup for every seat of the plan."""
    ev, old = p.ev, {(s, h): k for s, h, k in p.ev.old}
    E = sorted(seats, key=lambda e: (e[1], e[0]))
    ix, lot = {e: i for i, e in enumerate(E)}, [p.lot[e] for e in E]
    share = shares(len(E), p.top_s, ev.weight)
    a, met, at, n = [-1] * len(E), {}, {}, [0] * len(p.S)            # who sits there; (s, h) -> seat; (s, k) -> seat
    worth = [[0] + [step(share[s], j, EVEN_S) for j in range(1, len(p.K) + 2)] for s in p.S]     # what the j-th meeting brings

    def val(i: int, s: int) -> int:
        h, k = E[i]
        return (WISH if ev.wish[s][h] else 0) + (KEEP if old.get((s, h)) == k else 0)

    def take(i: int, s: int) -> None:
        a[i], met[s, E[i][0]], at[s, E[i][1]] = s, i, i
        n[s] += 1

    def drop(i: int) -> None:
        s, a[i] = a[i], -1
        del met[s, E[i][0]], at[s, E[i][1]]
        n[s] -= 1

    def free(i: int, s: int) -> bool:
        return (s, E[i][0]) not in met and (s, E[i][1]) not in at and n[s] < ev.cap_s[s]

    for e, s in p.fixed.items():
        take(ix[e], s)
    held = {ix[e] for e in p.fixed}
    for s, h, k in ev.old:
        i = ix.get((h, k))
        if i is not None and a[i] < 0 and s in lot[i] and free(i, s):
            take(i, s)

    def seat(i: int, deep: int, seen: frozenset = frozenset()) -> bool:
        """Somebody for an empty seat. If nobody is free, a startup moves here and its own seat is filled the same way."""
        now = [s for s in lot[i] if free(i, s)]
        if now:
            take(i, max(now, key=lambda s: (worth[s][n[s] + 1] + val(i, s), rnd.random())))
            return True
        if not deep:
            return False
        ways = []
        for s in lot[i]:
            x, y = met.get((s, E[i][0])), at.get((s, E[i][1]))
            j = x if y is None else y if x is None else None          # one seat stands in the way, not two
            if j is not None and j not in held and j not in seen:
                ways.append((s, j))
        rnd.shuffle(ways)
        for s, j in ways[:12]:
            drop(j)
            take(i, s)
            if seat(j, deep - 1, seen | {i, j}):
                return True
            drop(i)
            take(j, s)
        return False

    for deep in range(5):
        for i in sorted((i for i in range(len(E)) if a[i] < 0), key=lambda i: (E[i][1], len(lot[i]))):
            if not deep or time.time() < until:
                seat(i, deep)

    at_k = defaultdict(list)
    for i, (_, k) in enumerate(E):
        at_k[k].append(i)
    order, idle = [i for i in range(len(E)) if i not in held], 0
    while order and idle < 2 and time.time() < until:
        rnd.shuffle(order)
        better = False
        for c, i in enumerate(order):
            if c % 64 == 0 and time.time() > until:
                break
            s0, (h, k) = a[i], E[i]
            if s0 < 0:
                better |= seat(i, 2)
                continue
            v0, best, do = val(i, s0), 0, None
            lose = v0 + worth[s0][n[s0]]
            for s in lot[i]:                                   # somebody with fewer meetings, or one the partner asked for
                if s != s0 and free(i, s):
                    gain = val(i, s) + worth[s][n[s] + 1] - lose
                    if gain > best:
                        best, do = gain, (s, None)
            for j in at_k[k]:                                  # two startups of the same round change tables
                s = a[j]
                if j != i and s >= 0 and j not in held and s in lot[i] and s0 in lot[j] and (s, h) not in met and (s0, E[j][0]) not in met:
                    gain = val(i, s) + val(j, s0) - v0 - val(j, s)
                    if gain > best:
                        best, do = gain, (s, j)
            if do:
                s, j = do
                drop(i)
                if j is not None:
                    drop(j)
                    take(j, s0)
                take(i, s)
                better = True
        idle = 0 if better else idle + 1
    return [(s, *E[i]) for i, s in enumerate(a) if s >= 0]


def close_gaps(p: Plan, got: list) -> list:
    """A seat nobody could take leaves a hole in the partner's day: its last meeting (or its first) moves into it."""
    if p.ev.packing == "soft":
        return got
    front, mine, at, load = p.ev.packing == "front", defaultdict(dict), {(s, k) for s, _, k in got}, defaultdict(int)
    for s, h, k in got:
        mine[h][k] = s
        load[k] += 1
    for h, seat in mine.items():
        for d in sorted({p.ev.day[k] for k in seat}):
            ks = p.on[h, d]
            for _ in ks:
                on = [k for k in ks if k in seat]
                move = next(((k, e) for k in ks if k not in seat and k < on[-1] and (front or k > on[0]) for e in ([on[-1]] if front else [on[-1], on[0]])
                             if (h, e) not in p.fixed and seat[e] in p.lot[h, k] and (seat[e], k) not in at and load[k] < p.room[k]), None)
                if not move:
                    break
                k, e = move
                seat[k] = s = seat.pop(e)
                at.discard((s, e))
                at.add((s, k))
                load[e] -= 1
                load[k] += 1
    return [(s, h, k) for h, seat in mine.items() for k, s in seat.items()]


def exact(p: Plan, hint: list, polish: dict, seconds: float) -> tuple[list, dict, bool]:
    """The best schedule for a small event, from a good one: (meetings, pitch polishing, whether nothing better exists)."""
    ev, m = p.ev, cp_model.CpModel()
    keys = {(s, h, k) for (h, k), l in p.lot.items() for s in l} | set(ev.fixed)
    x = {e: m.new_bool_var("") for e in sorted(keys)}
    by = [defaultdict(list) for _ in range(6)]
    pair, s_k, h_k, by_k, by_s, by_h = by
    for (s, h, k), v in x.items():
        for d, e in zip(by, ((s, h), (s, k), (h, k), k, s, h)):
            d[e].append(v)
    for e in ev.fixed:
        m.add(x[e] == 1)
    set_, by_c = {(s, ev.day[k]): k for s, k in ev.fixed_polish}, defaultdict(list)
    q = {(e, k): m.new_bool_var("") for e, l in ({e: [k] for e, k in set_.items()} | {e: l for e, l in ev.polish.items() if e not in set_}).items() for k in l}
    for (e, k), v in q.items():
        s_k[e[0], k].append(v)
        by_c[e].append(v)
        by_c[k].append(v)
        if e in set_:
            m.add(v == 1)
    for e, vs in by_c.items():
        m.add(sum(vs) <= (1 if isinstance(e, tuple) else max(ev.coaches, sum(k == e for k in set_.values()))))
    for d in (pair, s_k, h_k):
        for vs in d.values():
            m.add_at_most_one(vs)
    for k, vs in by_k.items():
        m.add(sum(vs) <= p.room[k])
    terms = [(v, (WISH if ev.wish[s][h] else 0) - (p.idx[k] if ev.early else 0)) for (s, h, k), v in x.items()]
    terms += [(x[e], KEEP + STAY) for e in set(ev.old) if e in x]
    terms += [(v, LESSON + (KEEP if (e[0], k) in ev.old_polish else 0)) for (e, k), v in q.items()]
    share_s = shares(len(hint), p.top_s, ev.weight)
    for who, top, share, cost, first in ((by_s, p.top_s, share_s, EVEN_S, 0), (by_h, p.top_h, p.share_h, EVEN_H if ev.even_h else 0, COVER)):
        for i, vs in who.items():
            z = [m.new_bool_var("") for _ in range(min(top[i], len(vs)))]
            for a, b in zip(z, z[1:]):
                m.add_implication(b, a)
            m.add(sum(z) == sum(vs))
            terms += [(v, (0 if first else BASE) + step(share[i], j, cost) + (first if j == 1 else 0)) for j, v in enumerate(z, 1)]
    for (h, d), l in p.on.items():
        held = [i for i, k in enumerate(l) if (h, k) in p.fixed]
        if held and held[-1] - held[0] + 1 != len(held):
            continue                                       # there is a hole already between meetings that stay
        on = [sum(h_k[h, k]) if h_k[h, k] else 0 for k in l]
        if ev.packing == "front" and not (held and held[0]):
            for a, b in zip(on, on[1:]):
                m.add(b <= a)
        else:
            starts = [m.new_bool_var("") for _ in l]
            for v, a, b in zip(starts, [0] + on, on):
                m.add(v >= b - a)
            if ev.packing == "soft":
                terms += [(v, -4_000) for v in starts]
            else:
                m.add(sum(starts) <= 1)
    good = set(hint)
    for e, v in x.items():
        m.add_hint(v, e in good)
    for (e, k), v in q.items():
        m.add_hint(v, polish.get(e) == k)
    m.maximize(cp_model.LinearExpr.weighted_sum([t[0] for t in terms], [t[1] for t in terms]))
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = seconds
    solver.parameters.num_workers = 8
    solver.parameters.relative_gap_limit = 0.0005         # less than one wish
    code = solver.solve(m)
    if code not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return [], polish, False
    return [e for e, v in x.items() if solver.boolean_value(v)], {e: k for (e, k), v in q.items() if solver.boolean_value(v)}, code == cp_model.OPTIMAL


def score(p: Plan, got: list) -> float:
    """How good a schedule is: meetings, nobody without one, even shares, wishes, no holes, little changed."""
    ev, n_s, n_h, on = p.ev, [0] * len(p.S), [0] * len(p.H), defaultdict(list)
    for s, h, k in got:
        n_s[s] += 1
        n_h[h] += 1
        on[h, ev.day[k]].append(p.pos[h, k])
    share = shares(len(got), p.top_s, ev.weight)
    gaps = 0 if ev.packing == "soft" else sum(max(l) - (0 if ev.packing == "front" else min(l)) + 1 - len(l) for l in on.values())
    return (BASE * len(got) + COVER * sum(x > 0 for x in n_h) + sum(WISH * ev.wish[s][h] - p.idx[k] * ev.early for s, h, k in got) - GAP * gaps
            + KEEP * len(set(got) & set(ev.old)) - EVEN_S * sum((x - y) ** 2 for x, y in zip(n_s, share))
            - (EVEN_H * sum((x - y) ** 2 for x, y in zip(n_h, p.share_h)) if ev.even_h else 0))


def plan(ev: Event, seconds: float = 10.0, seed: int = 1) -> tuple[list, list, bool]:
    """The whole schedule: meetings [(s, h, k)], pitch polishing [(s, k)], and whether it is certain that nothing better exists."""
    t0, rnd, shut, best, got = time.time(), random.Random(seed), set(), None, []
    polish = lessons(ev)
    busy = {(s, k) for (s, _), k in polish.items()}
    every = whole = Plan(ev)
    if busy:
        every = Plan(replace(ev, av_s=[[a and (s, k) not in busy for k, a in enumerate(l)] for s, l in enumerate(ev.av_s)]))
    small = sum(len(l) for l in whole.lot.values()) <= SMALL
    turn = min(seconds / 3, 0.25 + len(ev.av_h) * len(ev.day) / 5000)         # about a second for 48 partners and 84 rounds
    while True:                                    # a seat that nobody can take is given up, and the tables are planned again without it
        p = Plan(every.ev, shut) if shut else every
        seats = settle(p, {(h, k) for _, h, k in ev.old} if ev.old else rough(p), turn, rnd)
        now = fill(p, seats, min(t0 + seconds, time.time() + 2 * turn), rnd)
        empty = seats - {(h, k) for _, h, k in now} - set(p.fixed)
        now = close_gaps(p, now)
        if best is None or score(every, now) > best:
            best, got = score(every, now), now
        if not empty or time.time() + 1.5 * turn > t0 + (min(2.0, seconds / 3) if small else seconds):
            break
        shut |= empty
    sure = False
    if small and got:
        now, then, sure = exact(whole, got, polish, max(1.0, t0 + seconds - time.time()))
        if now and (sure or LESSON * len(then) + score(whole, now) > LESSON * len(polish) + score(whole, got)):
            got, polish = now, then
    return got, [(s, k) for (s, _), k in polish.items()], sure
