// Checks the rules of the on-site screen (onsite/rules.js) on made-up events:  node tools/check_onsite.js [events] [seed]
// After every random step nobody may sit at two tables, somebody who is away may not get a meeting, limits and excluded
// partners hold, the saved step must give the same state on another device, and undo must give the state before.
const R = require("../onsite/rules.js"), NS = "No-Show";
const EVENTS = +(process.argv[2] || 3000); let seed = +(process.argv[3] || 1);
const rnd = () => { seed = (seed * 1664525 + 1013904223) >>> 0; return seed / 4294967296; };
const int = (a, b) => a + Math.floor(rnd() * (b - a + 1)), pick = (l) => l[int(0, l.length - 1)], chance = (p) => rnd() < p;
const trouble = {}, fail = (what, where) => { (trouble[what] = trouble[what] || []).push(where); };

function event() {
  const slots = [], tables = int(1, 5), days = int(1, 3), ODD = ["O'Neil \"Q\"", "<b>x</b>", "메디키", "푸드텍 & Co", "A,B;C\\D"];
  for (let d = 0; d < days; d++) for (let i = 0, n = int(2, 6); i < n; i++) slots.push([d, 540 + i * 20, 560 + i * 20]);
  const side = (p) => Array.from({ length: int(1, 12) }, (_, i) => ({ name: (chance(0.1) ? pick(ODD) : p) + i, who: "김지우", max: chance(0.3) ? int(1, 5) : null, av: slots.map(() => (chance(0.85) ? "1" : "0")).join("") }));
  const startups = side("S"), hosts = side("H"), some = (p) => hosts.map((_, i) => i).filter(() => chance(p)), n = {}, met = new Set(), meetings = [];
  startups.forEach((x) => { x.no = some(0.15); x.pref = some(0.2); x.pri = chance(0.2); });
  slots.forEach((_, k) => {
    const busy = new Set();
    for (let t = 1; t <= tables; t++) for (let tries = 0; tries < 8; tries++) {
      const a = int(0, startups.length - 1), b = int(0, hosts.length - 1), s = startups[a], h = hosts[b], two = [["s" + a, s], ["h" + b, h]];
      if (met.has(a + "|" + b) || s.no.includes(b) || two.some(([i, x]) => busy.has(i) || x.av[k] !== "1" || (x.max != null && (n[i] || 0) >= x.max))) continue;
      two.forEach(([i]) => { busy.add(i); n[i] = (n[i] || 0) + 1; }); met.add(a + "|" + b);
      if (chance(0.8)) meetings.push([a, b, k, t, 0]);
      break;
    }
  });
  return { ev: "e", tables: tables, tz: "America/Los_Angeles", lang: "ko", names: { table: "테이블" }, slots: slots, startups: startups, hosts: hosts, meetings: meetings, parked: [], polish: [],
    days: Array.from({ length: days }, (_, i) => ({ title: "Day " + (i + 1), short: "1/" + (6 + i), date: "2027-01-0" + (6 + i) })), statuses: {}, absent: {}, outs: [], contacts: { startup: {}, host: {} } };
}
const same = (st) => { const kv = (o) => Object.keys(o).filter((k) => o[k]).sort().map((k) => [k, o[k]]);
  return JSON.stringify([st.meetings.map((m) => [m.id, m.k, m.table]).sort(), st.parked.map((p) => [p.id, p.day, p.start, p.table]).sort(), kv(st.statuses), kv(st.absent), kv(st.av.startup), kv(st.av.host)]); };
const counts = (st) => { const n = {}; st.meetings.forEach((m) => { if (st.statuses[m.id] !== NS) R.SIDES.forEach((sd) => { n[sd + m[sd]] = (n[sd + m[sd]] || 0) + 1; }); }); return n; };

function check(D, was, st, what, where) {
  const seen = new Set(), before = counts(was), after = counts(st);
  st.meetings.forEach((m) => {
    [m.id, m.k + "s" + m.startup, m.k + "h" + m.host, m.k + "t" + m.table].forEach((x) => { if (seen.has(x)) fail(what + ": twice at one time", where); seen.add(x); });
    const o = was.meetings.find((x) => x.id === m.id);
    if (o && o.k === m.k) return;
    if (R.SIDES.some((sd) => st.av[sd][m[sd]][m.k] !== "1")) fail(what + ": somebody who is away got a meeting", where);
    if (D.co.startup[m.startup].no.has(m.host)) fail(what + ": a pair the partner excluded", where);
  });
  st.parked.forEach((p) => { if (seen.has(p.id)) fail(what + ": placed and unplaced at once", where); });
  if (what !== "undo later") R.SIDES.forEach((sd) => D[sd + "s"].forEach((x) => { const i = sd + x.name; if (x.max != null && after[i] > x.max && after[i] > (before[i] || 0)) fail(what + ": more meetings than wanted", where); }));
}

for (let i = 0; i < EVENTS; i++) {
  const start = seed, got = R.read(event()), D = got.D, log = [], now = { date: pick(D.days).date, min: pick([500, 545, 565, 605, 700]) };
  let S = got.st;
  const commit = (next, what) => {
    const was = S, wire = JSON.parse(JSON.stringify({ op: R.diff(was, next), back: R.back(was, next) })), there = R.play(R.copy(was), wire.op), undone = R.undo(there, wire.back);
    if (same(there) !== same(next)) fail(what + ": another device sees something else", start);
    if (!undone || same(undone) !== same(was)) fail(what + ": undo is not the state before", start);
    check(D, was, next, what, start); log.push(wire.back); S = there;
  };
  for (let j = 0; j < 8; j++) {
    const st = R.copy(S), open = R.openings(D, S, now), day = int(0, D.days.length - 1), today = D.days[day].date === now.date, what = pick(["miss", "miss", "put", "put", "leave", "fill", "undo", "done"]);
    if (what === "miss" && st.meetings.length) { const m = pick(st.meetings); st.statuses[m.id] = NS; st.absent[m.id] = pick(["s", "h", "b"]); commit(st, what); }
    if (what === "put" && open.length) { const seat = pick(open), c = pick(R.cands(D, S, seat).concat(null)); if (c) { R.put(D, st, seat, c); commit(st, c.back ? "trade" : what); } }
    if (what === "fill" && open.length) { R.plan(D, st, open); commit(st, what); }
    if (what === "leave" && D.days[day].date >= now.date) {
      const sd = pick(R.SIDES), first = today ? D.slots.find((x) => x.day === day && R.phase(D, x, now) !== "past") : null; if (today && !first) continue;
      const out = R.leave(D, st, sd, pick(D[sd + "s"]).name, day, first && first.k, {}); if (chance(0.7)) R.plan(D, st, out.map((m) => ({ k: m.k, table: m.table, mid: m.id, keep: R.keepOf(D, st, m, m.k) })));
      commit(st, what);
    }
    if (what === "done" && st.meetings.length) { S = st; S.statuses[pick(S.meetings).id] = "Done"; }
    if (what === "undo" && log.length) {
      const next = R.undo(S, log.splice(int(0, log.length - 1), 1)[0]);
      if (next) { check(D, S, next, "undo later", start); if (S.meetings.some((m) => S.statuses[m.id] === "Done" && !next.meetings.some((x) => x.id === m.id && x.k === m.k))) fail("undo later: a finished meeting is gone", start); S = next; }
    }
  }
}

// finding somebody, and the calendar file
const F = R.read({ ev: "e", tables: 10, tz: "America/Los_Angeles", names: {}, days: [{ title: "Day 1", date: "2027-01-06" }], slots: [[0, 540, 560]], meetings: [[0, 0, 0, 7, 0]], parked: [], polish: [], statuses: {}, absent: {}, outs: [],
  startups: [{ name: "MediKey", who: "이민준", no: [], pref: [], av: "1" }], hosts: [{ name: "Sunrise Ventures", who: "Marcus Reed", av: "1" }], contacts: { startup: { MediKey: { kr: "메디키" } }, host: {} } });
[["메디키 안옴", "miss", "MediKey"], ["ㅁㄷㅋ", "", "MediKey"], ["medikey no-show", "miss", "MediKey"], ["메디키 오늘 못 와요", "away", "MediKey"], ["marcus", "", "Sunrise Ventures"], ["sunrise 완료", "done", "Sunrise Ventures"]]
  .forEach(([q, want, name]) => { const r = R.find(F.D, q); if (r.want !== want || (r.hits[0] || {}).name !== name) fail("search: " + q, JSON.stringify([r.want, r.hits])); });
if (R.find(F.D, "테이블 7").table !== 7) fail("search: a table", "");
const ics = R.ics(F.D, F.st.meetings, "startup", () => ({ title: "Sunrise, 테이블 7", place: "테이블 7", note: "" }));
if (!ics.includes("DTSTART:20270106T170000Z") || !ics.includes("SUMMARY:Sunrise\\, 테이블 7") || ics.split("\r\n").some((l) => Buffer.byteLength(l) > 75)) fail("calendar file", ics);

const kinds = Object.keys(trouble);
kinds.forEach((k) => console.log(trouble[k].length + " x " + k + "  (first: seed " + trouble[k][0] + ")"));
console.log(EVENTS + " events, " + (kinds.length ? kinds.length + " kinds of trouble" : "no trouble"));
process.exit(kinds.length ? 1 : 0);
