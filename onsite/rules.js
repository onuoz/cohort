// What the on-site screen knows: who sits where, who can step in, what a change does and who has to hear about it.
// Nothing is drawn here, so the same file also runs in Node (tools/check_onsite.js).
(function (root) {
  "use strict";
  const R = {}, SIDES = ["startup", "host"], NS = "No-Show";
  const away = (sd) => (sd === "startup" ? "host" : "startup");
  const split = (id) => { const i = id.indexOf("|"); return { startup: id.slice(0, i), host: id.slice(i + 1) }; };
  const meeting = (id, k, table, lock) => Object.assign({ id: id, k: k, table: table, lock: !!lock }, split(id));
  const parked = (id, day, start, end, table) => Object.assign({ id: id, day: day, start: start, end: end, table: table }, split(id));
  R.SIDES = SIDES; R.other = away; R.split = split;

  // ---------------- what the server sends -> names and rules (D), and the state that changes ----------------
  R.read = function (d) {
    const D = Object.assign({}, d), id = (a, b) => d.startups[a].name + "|" + d.hosts[b].name;
    D.slots = d.slots.map((x, k) => ({ k: k, day: x[0], start: x[1], end: x[2] }));
    D.co = { startup: {}, host: {} };
    d.startups.forEach((x) => { D.co.startup[x.name] = Object.assign({}, x, { no: new Set(x.no.map((i) => d.hosts[i].name)), pref: new Set(x.pref.map((i) => d.hosts[i].name)) }); });
    d.hosts.forEach((x) => { D.co.host[x.name] = x; });
    const st = {
      meetings: d.meetings.map((x) => meeting(id(x[0], x[1]), x[2], x[3], x[4])),
      parked: d.parked.map((x) => parked(id(x[0], x[1]), x[2], x[3], x[4], x[5])),
      polish: d.polish.map((x) => ({ startup: d.startups[x[0]].name, k: x[1] })),
      statuses: Object.assign({}, d.statuses), absent: Object.assign({}, d.absent), outs: d.outs.slice(), av: { startup: {}, host: {} },
    };
    d.startups.forEach((x) => { st.av.startup[x.name] = x.av; });
    d.hosts.forEach((x) => { st.av.host[x.name] = x.av; });
    return { D: D, st: st };
  };
  R.copy = (st) => ({ meetings: st.meetings.slice(), parked: st.parked.slice(), polish: st.polish.slice(), statuses: Object.assign({}, st.statuses),
    absent: Object.assign({}, st.absent), outs: st.outs.slice(), av: { startup: Object.assign({}, st.av.startup), host: Object.assign({}, st.av.host) } });

  // ---------------- the clock: {date: "2027-01-06", min: 662} at the event ----------------
  R.phase = function (D, sl, now) {
    const d = (D.days[sl.day] || {}).date;
    if (!d || d > now.date) return "next";
    return d < now.date ? "past" : now.min < sl.start ? "next" : now.min < sl.end ? "now" : "past";
  };
  R.focus = (D, now) => D.slots.find((x) => R.phase(D, x, now) === "now") || D.slots.find((x) => R.phase(D, x, now) === "next") || D.slots[D.slots.length - 1];
  // a status set by hand, else what the clock says
  R.status = (D, st, m, now) => { const s = st.statuses[m.id]; return s && s !== "Scheduled" && s !== "Ongoing" ? s : { past: "Done", now: "Ongoing", next: "Scheduled" }[R.phase(D, D.slots[m.k], now)]; };

  // ---------------- who can take a seat ----------------
  // seat: {k, table, keep: {startup or host that stays}, mid: the meeting it had}. The rules are those of the schedule: free in that
  // round, there that day, a partner's limits, never the same pair twice. Best first; tier 1 takes a later meeting of the one that
  // stays, and gives its time to the meeting that did not happen where that fits (back); tier 2 was missing today.
  R.cands = function (D, st, seat) {
    const k = seat.k, day = D.slots[k].day, keep = seat.keep || {}, busy = { startup: new Set(), host: new Set() }, n = {}, placed = {}, miss = {}, came = {}, next = {}, near = new Set(), here = new Set(), wait = {};
    const cur = st.meetings.find((m) => m.k === k && m.table === seat.table), late = (o, x, v) => { if (!(o[x] >= v)) o[x] = v; };
    const missed = (m, start) => SIDES.forEach((sd) => { if (st.absent[m.id] !== away(sd)[0]) late(miss, m[sd], start); });   // an unknown side counts for both
    st.meetings.forEach((m) => {
      placed[m.id] = m;
      const gone = st.statuses[m.id] === NS, same = D.slots[m.k].day === day;
      if (gone && same) missed(m, D.slots[m.k].start);
      if (st.statuses[m.id] === "Done" && same) SIDES.forEach((sd) => late(came, m[sd], D.slots[m.k].start));
      if (m.k === k && m !== cur) SIDES.forEach((sd) => busy[sd].add(m[sd]));
      if (!gone) SIDES.forEach((sd) => {
        n[m[sd]] = (n[m[sd]] || 0) + 1;
        if (same && m.k > k && !(next[m[sd]] < m.k)) next[m[sd]] = m.k;
        if (same && Math.abs(m.k - k) === 1) near.add(m[sd]);
        if (same && m !== cur) here.add(m[sd]);
      });
    });
    st.parked.forEach((p) => { if (st.statuses[p.id] !== NS) wait[p.id] = true; else if (p.day === day && p.end) missed(p, p.start); });
    const shy = (x) => miss[x] !== undefined && !(came[x] > miss[x]);                                    // was not there today, and has not been seen since
    st.polish.forEach((p) => { if (p.k === k) busy.startup.add(p.startup); });
    const full = (sd, x) => { const c = D.co[sd][x]; return c && c.max != null && (n[x] || 0) >= c.max; };   // has all the meetings it wants
    const free = (sd) => (keep[sd] ? [keep[sd]] : D[sd + "s"].map((x) => x.name)).filter((x) => D.co[sd][x] && (st.av[sd][x] || "")[k] === "1" && !busy[sd].has(x));
    const S_ = free("startup"), H_ = free("host"), mean = D.startups.reduce((a, x) => a + (n[x.name] || 0), 0) / (D.startups.length || 1), out = [];
    const side = keep.host ? "startup" : keep.startup ? "host" : "", lost = side && seat.mid && split(seat.mid)[side];
    const later = (m) => lost && !full(side, lost) && !full(away(side), keep[away(side)]) && (st.av[side][lost] || "")[m.k] === "1" && !st.meetings.some((x) => x.k === m.k && x.id !== seat.mid && x[side] === lost) && !(side === "startup" && st.polish.some((p) => p.k === m.k && p.startup === lost));
    S_.forEach((s) => H_.forEach((h) => {
      const id = s + "|" + h, c = D.co.startup[s], was = placed[id];
      if ((cur && cur.id === id) || st.statuses[id] === NS || c.no.has(h)) return;
      if (was && (was.k <= k || was.lock || st.statuses[id])) return;                                    // met already, or fixed by hand
      if (!was && (full("startup", s) || full("host", h))) return;
      const who = side === "host" ? h : s, gone = side ? shy(who) : shy(s) || shy(h), back = !!was && later(was);
      out.push({ id: id, startup: s, host: h, who: who, side: side, pull: was || null, back: back, pref: c.pref.has(h), pri: !!c.pri && side !== "host", wait: !!wait[id],
        n: n[who] || 0, few: side !== "host" && (n[s] || 0) <= mean - 2, next: next[who], shy: gone, tier: gone ? 2 : was ? 1 : 0,
        score: (c.pref.has(h) ? 70 : 0) + (wait[id] ? 40 : 0) + (c.pri && side !== "host" ? 18 : 0) + (mean - (n[s] || 0)) * 7 - (n[h] || 0) * 0.6 + (near.has(who) ? 5 : 0) + (here.has(who) ? 25 : 0)      // whoever has other meetings today is around
          + (back ? 60 + (D.slots[was.k].day !== day ? 15 : 0) : 0) });
    }));
    return out.sort((a, b) => a.tier - b.tier || b.score - a.score || a.id.localeCompare(b.id));
  };

  // the side that is there, for finding somebody to sit with it
  R.keepOf = function (D, st, m, k) {
    const ab = st.absent[m.id], sd = ab === "s" ? "host" : ab === "h" ? "startup" : "";
    if (!sd || (st.av[sd][m[sd]] || "")[k] !== "1" || st.meetings.some((x) => x.k === k && x.id !== m.id && x[sd] === m[sd])) return {};
    return { [sd]: m[sd] };
  };

  // seats that lost their meeting, from the running round on. A meeting taken out remembers its round and table.
  R.openings = function (D, st, now) {
    const taken = new Set(st.meetings.map((m) => m.k + "|" + m.table)), seats = new Map();
    st.meetings.forEach((m) => { if (st.statuses[m.id] === NS && R.phase(D, D.slots[m.k], now) !== "past") seats.set(m.k + "|" + m.table, { k: m.k, table: m.table, mid: m.id, keep: R.keepOf(D, st, m, m.k), asked: !!st.absent[m.id] }); });
    st.parked.forEach((p) => {
      if (!p.end || !p.table) return;
      const sl = D.slots.find((x) => x.day === p.day && x.start === p.start);
      if (!sl || taken.has(sl.k + "|" + p.table) || R.phase(D, sl, now) === "past") return;
      seats.set(sl.k + "|" + p.table, { k: sl.k, table: p.table, mid: p.id, keep: R.keepOf(D, st, p, sl.k), asked: true, out: true });
    });
    return Array.from(seats.values()).sort((a, b) => a.k - b.k || a.table - b.table);
  };

  // ---------------- changes: each works on a copy of the state; diff() turns two states into the step that is saved ----------------
  R.put = function (D, st, seat, c) {
    const cur = st.meetings.find((m) => m.k === seat.k && m.table === seat.table), sl = D.slots[seat.k];
    if (cur) { st.meetings = st.meetings.filter((m) => m !== cur); st.parked = st.parked.filter((p) => p.id !== cur.id).concat(parked(cur.id, sl.day, sl.start, sl.end, cur.table)); }
    st.meetings = st.meetings.filter((m) => m.id !== c.id).concat(meeting(c.id, seat.k, seat.table, false));
    st.parked = st.parked.filter((p) => p.id !== c.id);
    delete st.statuses[c.id]; delete st.absent[c.id];
    if (c.back) { st.meetings.push(meeting(seat.mid, c.pull.k, c.pull.table, false)); st.parked = st.parked.filter((p) => p.id !== seat.mid); delete st.statuses[seat.mid]; delete st.absent[seat.mid]; }
  };
  // cannot come any more: from = first round it misses today; null = a whole day, told in advance
  R.leave = function (D, st, sd, name, day, from, skip) {
    const today = from != null, out = st.meetings.filter((m) => m[sd] === name && D.slots[m.k].day === day && (!today || m.k >= from) && st.statuses[m.id] !== "Done" && !(skip || {})[m.id]);
    const ids = new Set(out.map((m) => m.id));
    st.meetings = st.meetings.filter((m) => !ids.has(m.id));
    st.parked = st.parked.filter((p) => !ids.has(p.id)).concat(out.map((m) => { const sl = D.slots[m.k]; return parked(m.id, sl.day, sl.start, sl.end, m.table); }));
    out.forEach((m) => { if (today) st.statuses[m.id] = NS; else delete st.statuses[m.id]; st.absent[m.id] = sd[0]; });
    if (sd === "startup") st.polish = st.polish.filter((p) => !(p.startup === name && D.slots[p.k].day === day && (!today || p.k >= from)));
    st.av[sd][name] = Array.from(st.av[sd][name] || "").map((c, k) => (D.slots[k].day === day && (!today || k >= from) ? "0" : c)).join("");
    return out.sort((a, b) => a.k - b.k);
  };
  // the best way to fill several seats, each choice aware of the ones before it. Changes st; returns [{seat, c}]
  R.plan = function (D, st, seats) {
    return seats.map((seat) => {
      const l = R.cands(D, st, seat), free = (x) => x.tier === 0;
      const c = l.find(free) || l.find((x) => x.tier === 1 && x.back) || (Object.keys(seat.keep || {}).length ? R.cands(D, st, Object.assign({}, seat, { keep: {} })).find(free) : null);
      if (c) R.put(D, st, seat, c);
      return { seat: seat, c: c || null };
    });
  };

  R.diff = function (a, b) {
    const op = { t: "edit", del: [], add: [], park: [], unpark: [], st: {}, ab: {}, polDel: [], polAdd: [], av: [] };
    const map = (l) => new Map(l.map((x) => [x.id, x])), A = map(a.meetings), B = map(b.meetings), P = map(a.parked), Q = map(b.parked);
    const moved = (x, y) => !y || x.k !== y.k || x.table !== y.table || x.lock !== y.lock;
    A.forEach((m, i) => { if (moved(m, B.get(i))) op.del.push([i, m.k]); });
    B.forEach((m, i) => { if (moved(m, A.get(i))) op.add.push([i, m.k, m.table, m.lock ? 1 : 0]); });
    Q.forEach((p, i) => { const o = P.get(i); if (!o || o.day !== p.day || o.start !== p.start || o.table !== p.table) op.park.push([i, p.day, p.start, p.end, p.table]); });
    P.forEach((p, i) => { if (!Q.has(i)) op.unpark.push(i); });
    [["statuses", "st"], ["absent", "ab"]].forEach((w) => new Set(Object.keys(a[w[0]]).concat(Object.keys(b[w[0]]))).forEach((i) => { if ((a[w[0]][i] || "") !== (b[w[0]][i] || "")) op[w[1]][i] = b[w[0]][i] || ""; }));
    const pol = (l) => new Set(l.map((p) => p.startup + "|" + p.k)), X = pol(a.polish), Y = pol(b.polish), pair = (s) => [s.slice(0, s.lastIndexOf("|")), +s.slice(s.lastIndexOf("|") + 1)];
    X.forEach((s) => { if (!Y.has(s)) op.polDel.push(pair(s)); });
    Y.forEach((s) => { if (!X.has(s)) op.polAdd.push(pair(s)); });
    SIDES.forEach((sd) => Object.keys(b.av[sd]).forEach((n) => { if (a.av[sd][n] !== b.av[sd][n]) op.av.push([sd, n, b.av[sd][n]]); }));
    return op;
  };
  R.play = function (st, op) {
    const set = (o, v) => Object.keys(v || {}).forEach((i) => { if (v[i]) o[i] = v[i]; else delete o[i]; });
    if (op.t === "outcome") { st.outs = st.outs.filter((o) => !(o[0] === op.mid && o[1] === op.type)); if (op.on) st.outs.push([op.mid, op.type]); return st; }
    const out = new Set((op.del || []).concat(op.add || []).map((x) => x[0])), gone = new Set((op.unpark || []).concat((op.park || []).map((p) => p[0]), (op.add || []).map((x) => x[0])));
    if (out.size) st.meetings = st.meetings.filter((m) => !out.has(m.id)).concat((op.add || []).map((x) => meeting(x[0], x[1], x[2], x[3])));
    if (gone.size) st.parked = st.parked.filter((p) => !gone.has(p.id)).concat((op.park || []).map((p) => parked(p[0], p[1], p[2], p[3], p[4])));
    (op.polDel || []).forEach((x) => { st.polish = st.polish.filter((p) => !(p.startup === x[0] && p.k === x[1])); });
    (op.polAdd || []).forEach((x) => { st.polish.push({ startup: x[0], k: x[1] }); });
    set(st.statuses, op.st); set(st.absent, op.ab);
    (op.av || []).forEach((x) => { st.av[x[0]][x[1]] = x[2]; });
    return st;
  };

  // the way back of a change from a to b, and the state it gives, or null when the seats, the times or the people are taken by
  // now, or when a meeting it would take out has taken place
  R.back = function (a, b) { const op = R.diff(b, a); return { op: op, there: op.add.map((x) => there(a, x)) }; };
  const there = (st, x) => { const p = split(x[0]); return SIDES.map((sd) => (st.av[sd][p[sd]] || "")[x[1]] === "1"); };
  R.undo = function (st, back) {
    const next = R.play(R.copy(st), back.op), seats = {}, once = (k) => { const ok = !seats[k]; seats[k] = 1; return ok; };
    const ok = back.op.del.every((x) => st.statuses[x[0]] !== "Done" && st.meetings.some((m) => m.id === x[0] && m.k === x[1])) && next.meetings.every((m) => [m.k + "|s|" + m.startup, m.k + "|h|" + m.host, m.k + "|t|" + m.table].every(once))
      && back.op.add.every((x, i) => there(next, x).every((v, j) => v || !(back.there[i] || [])[j]));
    return ok ? next : null;
  };

  // ---------------- who has to hear about a change: one entry per company, [{side, name, items: [{type, id, k, table, was}]}] ----------------
  R.tell = function (D, a, b, missing) {
    const out = new Map(), A = new Map(a.meetings.map((m) => [m.id, m])), B = new Map(b.meetings.map((m) => [m.id, m]));
    const at = (st, sd, n, k) => st.meetings.find((m) => m.k === k && m[sd] === n), skip = (m, sd) => (missing || {})[m[sd]] || b.absent[m.id] === sd[0] || a.absent[m.id] === sd[0] || b.absent[m.id] === "b";
    const say = (sd, m, type, was) => { const i = sd + "|" + m[sd]; if (!out.has(i)) out.set(i, { side: sd, name: m[sd], items: [] }); out.get(i).items.push({ type: type, id: m.id, k: m.k, table: m.table, was: was }); };
    B.forEach((m, id) => {
      const o = A.get(id); if (o && o.k === m.k && o.table === m.table) return;
      SIDES.forEach((sd) => {
        const p = (!o || o.k !== m.k) && at(a, sd, m[sd], m.k), was = p ? { other: p[away(sd)] } : {}, kept = o && at(b, sd, m[sd], o.k);     // whom it met at that time before; its own old time
        say(sd, m, o && !(p && kept) ? "moved" : p ? "swap" : "new", o && !(p && kept) ? Object.assign(was, { k: o.k }) : was);
      });
    });
    A.forEach((m, id) => { if (!B.has(id)) SIDES.forEach((sd) => { if (!skip(m, sd) && !at(b, sd, m[sd], m.k)) say(sd, m, "cancel", {}); }); });
    out.forEach((x) => x.items.sort((p, q) => p.k - q.k));
    return Array.from(out.values()).sort((x, y) => x.items[0].k - y.items[0].k || x.items[0].table - y.items[0].table || (x.side < y.side ? 1 : -1));
  };

  // ---------------- finding somebody: a name, a person, a table, first consonants (ㅁㄷㅋ), and what is wanted ("메디키 안옴") ----------------
  const CHO = "ㄱㄲㄴㄷㄸㄹㅁㅂㅃㅅㅆㅇㅈㅉㅊㅋㅌㅍㅎ";
  const cho = (s) => Array.from(s).map((c) => { const n = c.charCodeAt(0) - 0xac00; return n >= 0 && n < 11172 ? CHO[Math.floor(n / 588)] : c; }).join("");
  const flat = (s) => String(s || "").toLowerCase().replace(/[\s·.,\-_()'"&|/]+/g, "");
  const WANT = [["away", /(?:오늘|이제|먼저)?\s*(?:더\s*)?(?:못\s*(?:와|옴|온|오)\S*|먼저\s*(?:가|갔|간)\S*|갔\S*)|(?:오늘|이제)\s*(?:더\s*)?안\s*\S*|(?:can'?t|cannot)\s*come\S*|left(?:\s*early)?$/i],
    ["miss", /안\s*(?:와|왔|옴|온|오|보)\S*|노\s*쇼|불참|빠\S*$|no[\s-]*show|missing|absent|not\s+here/i], ["done", /\s(?:완료|끝\S*|done)\s*$/i], ["", /\s(?:어디\S*|언제\S*|where|next)\s*\??\s*$/i]];
  R.find = function (D, q) {
    let t = String(q || "").trim(), want = "";
    for (const w of WANT) { const s = t.replace(w[1], " ").trim(); if (s !== t && s) { t = s; want = w[0]; break; } }
    const f = flat(t), hits = [], num = /^(?:테이블|table|t)?\s*(\d{1,2})\s*번?(?:\s*테이블)?$/i.exec(t), only = /^[ㄱ-ㅎ]+$/.test(f);
    if (f) SIDES.forEach((sd) => D[sd + "s"].forEach((x) => {
      const c = ((D.contacts || {})[sd] || {})[x.name] || {}, own = [x.name, c.kr].map(flat).filter(Boolean), who = [x.who, c.contact].map(flat).filter(Boolean);
      const score = own.some((s) => s.startsWith(f) || (only && cho(s).startsWith(f))) ? 3 : own.some((s) => s.includes(f) || (only && cho(s).includes(f))) ? 2 : who.some((s) => s.includes(f) || (only && cho(s).startsWith(f))) ? 1 : 0;
      if (score) hits.push({ side: sd, name: x.name, score: score });
    }));
    hits.sort((a, b) => b.score - a.score || (a.side < b.side ? 1 : a.side > b.side ? -1 : 0) || a.name.localeCompare(b.name));
    return { want: want, text: t, table: num && +num[1] >= 1 && +num[1] <= D.tables ? +num[1] : 0, hits: hits };
  };

  // ---------------- one company's meetings, as a list and as a calendar file ----------------
  R.of = (st, sd, name) => st.meetings.filter((m) => m[sd] === name).sort((a, b) => a.k - b.k);
  function utc(date, min, tz) {              // a wall clock time at the event -> UTC
    const p = date.split("-").map(Number), guess = Date.UTC(p[0], p[1] - 1, p[2], 0, min), f = {};
    new Intl.DateTimeFormat("en-US", { timeZone: tz, hourCycle: "h23", year: "numeric", month: "numeric", day: "numeric", hour: "numeric", minute: "numeric" }).formatToParts(new Date(guess)).forEach((x) => { f[x.type] = +x.value; });
    return new Date(2 * guess - Date.UTC(f.year, f.month - 1, f.day, f.hour, f.minute));
  }
  R.ics = function (D, list, sd, words) {    // words(m) -> {title, place, note}
    const z = (d) => d.toISOString().replace(/[-:]|\.\d+/g, ""), txt = (s) => String(s || "").replace(/\\/g, "\\\\").replace(/([,;])/g, "\\$1").replace(/\r?\n/g, "\\n");
    const fold = (l) => { const out = []; let cur = "", n = 0; for (const c of l) { const b = new TextEncoder().encode(c).length; if (n + b > 73) { out.push(cur); cur = " "; n = 1; } cur += c; n += b; } out.push(cur); return out.join("\r\n"); };
    const rows = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Cohort//Business matching//EN", "CALSCALE:GREGORIAN", "METHOD:PUBLISH"], stamp = z(new Date());
    list.forEach((m) => {
      const sl = D.slots[m.k], date = D.days[sl.day].date, w = words(m); if (!date) return;
      const uid = Array.from(D.ev + m.id).reduce((h, c) => (h * 31 + c.codePointAt(0)) >>> 0, 7).toString(36) + "-" + m.k + "@cohort";
      rows.push("BEGIN:VEVENT", "UID:" + uid, "DTSTAMP:" + stamp, "DTSTART:" + z(utc(date, sl.start, D.tz)), "DTEND:" + z(utc(date, sl.end, D.tz)), "SUMMARY:" + txt(w.title), "LOCATION:" + txt(w.place),
        "DESCRIPTION:" + txt(w.note), "BEGIN:VALARM", "ACTION:DISPLAY", "TRIGGER:-PT10M", "DESCRIPTION:" + txt(w.title), "END:VALARM", "END:VEVENT");
    });
    return rows.concat("END:VCALENDAR").map(fold).join("\r\n") + "\r\n";
  };

  if (typeof module !== "undefined" && module.exports) module.exports = R;
  else root.FloorRules = R;
})(typeof window === "undefined" ? globalThis : window);
