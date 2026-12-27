// The on-site screen: what is going on now, every table of the round, finding a company, and the sheets that open from there.
// A press shows at once, goes to the server and is repeated on the server's state until that confirms it. What is on its way
// is also kept in this browser, so a lost connection or a closed page loses nothing.
(function () {
  "use strict";
  const R = window.FloorRules, $ = (id) => document.getElementById(id), NS = "No-Show";
  const send = (type, data) => window.parent.postMessage(Object.assign({ isStreamlitMessage: true, type: type }, data || {}), "*");
  let D = null, REAL = null, S = null;              // names and rules; the last state from the server; what is shown
  let queue = [], log = [], left = {};              // steps not confirmed yet; changes made here, newest first; seats left empty
  let at = null, stack = [], practice = null, toast = null, wall = false, ask = null, folds = {}, shown = {}, lost = false, drill = null;
  const T = (ko, en) => (D && D.lang === "ko" ? ko : en);
  const esc = (s) => String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const pad = (n) => String(n).padStart(2, "0"), fmt = (m) => pad(Math.floor(m / 60)) + ":" + pad(Math.floor(m % 60));
  const uid = () => Date.now().toString(36) + Math.random().toString(36).slice(2, 8);
  // the particle after a word: 메디키가, 푸드텍이
  const jo = (w, a, b) => { const c = String(w).trim().slice(-1), n = c.charCodeAt(0) - 0xac00; return w + (n >= 0 && n < 11172 ? (n % 28 ? a : b) : /[013678]/.test(c) || /(ng|[lmnpb])$/i.test(w) ? a : b); };
  const contact = (sd, n) => ((D.contacts || {})[sd] || {})[n] || {};
  const nick = (sd, n) => (D.lang === "ko" && contact(sd, n).kr) || n;                      // the name people here call it by
  const full = (sd, n) => { const k = nick(sd, n); return esc(k) + (k !== n ? "<i>" + esc(n) + "</i>" : ""); };
  const tb = (n) => D.names.table + " " + n, dayOf = (d) => (D.days[d] || {}).short || "", meet = (id) => S.meetings.find((m) => m.id === id);
  const live = () => !D.ro || !!practice, openSeats = (n) => n + (n > 1 ? " open seats" : " open seat");

  function clock() {
    if (practice) return practice.now;
    const p = {}, f = { year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", hourCycle: "h23" };
    try { new Intl.DateTimeFormat("en-CA", Object.assign({ timeZone: D.tz }, f)).formatToParts(new Date()).forEach((x) => { p[x.type] = x.value; }); }
    catch (e) { new Intl.DateTimeFormat("en-CA", f).formatToParts(new Date()).forEach((x) => { p[x.type] = x.value; }); }
    return { date: p.year + "-" + p.month + "-" + p.day, min: +p.hour * 60 + +p.minute };
  }
  const phase = (sl) => R.phase(D, sl, clock()), focus = () => R.focus(D, clock()), round = () => (at != null && D.slots[at]) || focus();
  const openings = () => R.openings(D, S, clock()).filter((x) => !left[x.k + "|" + x.table]);

  // ---------------- steps ----------------
  const store = () => "cohort-floor|" + D.ev;
  function keep() { if (!practice) try { localStorage.setItem(store(), JSON.stringify({ queue: queue, log: log, left: left })); } catch (e) { /* private window */ } }
  function push() { send("streamlit:setComponentValue", { value: { ev: D.ev, ops: queue.map((q) => q.op), ask: ask }, dataType: "json" }); }
  function step(op) {
    op = Object.assign({}, op, { id: uid(), ev: D.ev });
    S = R.play(R.copy(S), op);
    if (!practice) { queue.push({ op: op, at: Date.now() }); push(); }
    return op.id;
  }
  function rebuild() { S = R.copy(REAL); queue.forEach((q) => R.play(S, q.op)); }
  // one change to the schedule: shown, saved, and remembered with the way back and with who has to hear about it
  function commit(next, o) {
    const was = S, op = R.diff(was, next), back = R.back(was, next);
    op.off = o.off || []; back.op.off = op.off.map((x) => x.slice(0, 4).concat(x[4] ? 0 : 1));
    const e = { text: o.text, back: back, born: D.born || 0, tell: (o.tell || R.tell(D, was, next, o.missing)).map((t) => Object.assign({}, t, { told: false })), at: Date.now() };
    e.id = step(op); log = [e].concat(log).slice(0, 40); keep();
    toast = { id: e.id, text: e.text, until: Date.now() + 9000 };
    return e;
  }
  const remade = (e) => (e.born || 0) !== (D.born || 0);                                    // the schedule was made again since
  function undo(id) {
    const e = log.find((x) => x.id === id); if (!e) return;
    if (remade(e)) { note(T("그 뒤에 일정을 다시 만들어서 되돌릴 수 없어요. 필요하면 자리를 직접 바꿔 주세요.", "The schedule was made again since, so this cannot be undone. Change the seat by hand if needed.")); return; }
    const was = S, next = R.undo(S, e.back);
    if (!next) { note(T("그사이 다시 바뀐 미팅이라 되돌릴 수 없어요.", "These meetings have changed again since, so this cannot be undone.")); return; }
    const told = new Set(e.tell.filter((t) => t.told).map((t) => t.side + t.name));
    log = log.filter((x) => x !== e);
    if (told.size) commit(next, { text: T("되돌렸어요. 이미 알린 곳에 다시 알려 주세요.", "Undone. Please tell those you had told already."), off: e.back.op.off, tell: R.tell(D, was, next).filter((t) => told.has(t.side + t.name)) });
    else { step(e.back.op); keep(); note(T("되돌렸어요", "Undone")); }
  }
  const note = (text) => { toast = { text: text, until: Date.now() + 5000 }; };
  // why the server did not take a step: it is gone from the screen then
  const WHY = {
    taken: (w) => { const n = D.co.host[w] ? nick("host", w) : nick("startup", w); return T(jo(n, "이", "가") + " 방금 다른 테이블에 들어가서 저장하지 않았어요. 다시 골라 주세요.", n + " was just taken by another table, so this was not saved. Please pick again."); },
    full: (t) => T(jo(tb(t), "은", "는") + " 방금 다른 기기에서 먼저 채웠어요.", tb(t) + " was just filled on another device."),
    done: () => T("그사이 완료로 기록된 미팅이라 그대로 두었어요.", "That meeting was marked done meanwhile, so it was left as it is."),
    gone: () => T("다른 기기에서 먼저 바꾼 미팅이라 저장하지 않았어요. 다시 해 주세요.", "Another device changed that meeting first, so this was not saved. Please do it again."),
    noprog: () => T("성과를 적으려면 먼저 프로그램의 개요 탭에서 이 행사를 연결해 주세요.", "Link this event to a program first (Programs, Overview tab)."),
    keep: () => T("메모나 금액이 적힌 성과라 프로그램 화면에서 지워 주세요.", "That result has a note or an amount. Delete it in the program."),
  };
  const pending = () => log.reduce((n, e) => n + e.tell.filter((t) => !t.told).length, 0);

  // ---------------- small parts ----------------
  const btn = (label, act, o) => { o = o || {}; return '<button class="' + (o.c === undefined ? "b" : o.c) + '" data-act="' + act + '"' + Object.keys(o.d || {}).map((k) => " data-" + k + '="' + esc(o.d[k]) + '"').join("")
    + (o.p === undefined ? "" : ' aria-pressed="' + !!o.p + '"') + (o.x === undefined ? "" : ' aria-expanded="' + !!o.x + '"') + (o.off ? " disabled" : "") + (o.l ? ' aria-label="' + esc(o.l) + '"' : "") + ">" + label + "</button>"; };
  const icon = (c, act, l, o) => btn("<i></i>", act, Object.assign({ c: "ic " + c, l: l }, o || {}));
  const gone = (m, sd) => S.statuses[m.id] === NS && (S.absent[m.id] === sd[0] || S.absent[m.id] === "b");
  function pair(m, o) {
    o = o || {}; const cut = (sd) => (gone(m, sd) ? ' class="gone"' : "");
    return "<b" + cut("startup") + ">" + full("startup", m.startup) + "</b><small><span" + cut("host") + ">" + esc(nick("host", m.host)) + "</span>" + (o.more ? " · " + o.more : "") + "</small>";
  }
  const STATE = { Done: ["완료", "Done", "#34A562"], "No-Show": ["노쇼", "No-show", "#E5484D"], Ongoing: ["진행 중", "Now", "#2B65D9"], Scheduled: ["예정", "Upcoming", "#A0A0A7"] };
  const word = (s) => '<span class="dot" style="--c:' + STATE[s][2] + '">' + T(STATE[s][0], STATE[s][1]) + "</span>";
  const outs = (m) => S.outs.filter((o) => o[0] === m.id).map((o) => (D.types.find((t) => t[0] === o[1]) || [0, o[1]])[1]);
  const status = (m) => R.status(D, S, m, clock());

  function acts(m, long) {
    const sl = D.slots[m.k], ph = phase(sl), s = status(m), got = outs(m), here = tb(m.table) + " ", id = { id: m.id };
    if (!live()) return got.length && !long ? '<span class="dot" style="--c:#34A562">' + esc(got[0]) + "</span>" : word(s);
    const ok = (p) => btn(T("완료", "Done"), "done", { c: "b ok" + (s === "Done" && !p ? " auto" : ""), p: p, d: id, l: here + T("완료", "Done") });
    const no = (p) => btn(ph === "next" && !p ? T("못 와요", "Can't come") : T("노쇼", "No-show"), "miss", { c: "b no", p: p, d: id, l: here + T("노쇼", "No-show") });
    if (s === "Done" && (S.statuses[m.id] || got.length)) return ok(true) + btn(got.length ? esc(got[0]) + (got.length > 1 ? " +" + (got.length - 1) : "") : T("성과", "Result"), "open", { c: got.length ? "b ok" : "b go", p: got.length ? true : undefined, d: { type: "res", id: m.id }, l: here + T("성과", "Result") });
    if (s === NS) return no(true) + (ph !== "past" && !left[m.k + "|" + m.table] ? btn(T("채우기", "Fill"), "open", { c: "b go", d: { type: S.absent[m.id] ? "seat" : "who", id: m.id, k: m.k, t: m.table } }) : "");
    return ph === "next" ? no(false) : ok(false) + no(false);
  }
  function row(n, sl, next) {
    const m = S.meetings.find((x) => x.k === sl.k && x.table === n), nx = next && S.meetings.find((x) => x.k === next.k && x.table === n), can = live() && phase(sl) !== "past";
    const sub = m && !gone(m, "startup") && !gone(m, "host") && S.parked.some((p) => p.end && p.day === sl.day && p.start === sl.start && p.table === n);
    return '<li class="row"><span class="n">' + n + "</span>" + (m ? btn(pair(m, { more: sub ? '<span class="new">' + T("교체", "new") + "</span>" : "" }), "open", { c: "pair", d: { type: "meet", id: m.id } }) : '<div class="pair"><small>' + T("비어 있음", "Open") + "</small></div>")
      + '<div class="pair nx">' + (nx ? pair(nx) : "") + '</div><div class="acts">' + (m ? acts(m) : can ? btn(T("채우기", "Fill"), "open", { c: "b go", d: { type: "seat", k: sl.k, t: n } }) : "") + "</div></li>";
  }

  // ---------------- the top: the clock, what needs a look, the round ----------------
  function bars() {
    const ps = practice && [T("아무 테이블이나 <b>노쇼</b>를 눌러 보세요.", "Press <b>No-show</b> on any table."), T("잘했어요. 이제 검색창에 회사 이름과 '오늘 못 와요'를 적어 보세요.", "Well done. Now type a company's name and \"can't come\" in the search field."),
      T("다 해 봤어요. 현장에서도 똑같이 하면 돼요.", "That was all. It works the same on the day.")][Math.min(2, practice.step)];
    const late = lost || navigator.onLine === false || (queue.length && Date.now() - queue[0].at > 9000), n = queue.length;
    return (practice ? '<div class="tellbar blue"><span><b>' + T("연습", "Practice") + "</b> " + ps + "</span>" + (practice.step ? btn(T("다음 라운드", "Next round"), "later") : "") + btn(T("끝내기", "End"), "stop") + "</div>" : "")
      + (late && !practice ? '<div class="tellbar" role="status"><span>' + (n ? T("인터넷이 끊겼어요. 누른 것 " + n + "개는 이 기기에 남아 있고, 연결되면 저장돼요.", "No connection. " + n + (n > 1 ? " presses are" : " press is") + " kept on this device and saved once it is back.")
        : D.ro ? T("인터넷이 끊겼어요. 마지막으로 받은 내용이에요.", "No connection. This is the last state received.") : T("인터넷이 끊겼어요. 그대로 눌러도 돼요. 연결되면 저장돼요.", "No connection. You can go on, it is saved once it is back.")) + "</span></div>" : "")
      + (D.ro && !practice ? '<div class="tellbar blue"><span>' + (D.canEdit ? T("보기만 하는 중이에요.", "You are only looking.") : T("보기만 하는 중이에요. 기록하려면 맨 위의 편집을 누르세요.", "You are only looking. Press Edit at the top to record.")) + "</span>" + (D.canEdit ? btn(T("기록 시작", "Start recording"), "edit") : "") + "</div>" : "");
  }
  function headline(f) {
    const now = clock(), ph = phase(f), open = live() ? openings().filter((x) => D.slots[x.k].day === f.day) : [], here = open.filter((x) => x.k === f.k && ph === "now"), title = (D.days[f.day] || {}).title || "";
    if (here.length) {
      const l = here.map((x) => x.table).join(", ");
      return { hot: true, b: T(jo(D.names.table + " " + l, "이", "가") + " 비었어요", D.names.table + " " + l + (here.length > 1 ? " are open" : " is open")), s: T("눌러서 채우기", "Press to fill"), open: here };
    }
    if (open.length) return { hot: true, b: T("빈자리 " + open.length + "개", openSeats(open.length)), s: T("눌러서 채우기", "Press to fill"), open: open };
    if (ph === "now") return { b: T(fmt(f.start) + " 미팅 중", fmt(f.start) + " round is on"), s: T(Math.ceil(f.end - now.min) + "분 남았어요", Math.ceil(f.end - now.min) + " min left") };
    if (ph === "past") return { b: T("행사가 끝났어요", "The event is over"), s: title };
    const today = (D.days[f.day] || {}).date === now.date, first = !D.slots.some((x) => x.day === f.day && x.k < f.k);
    if (!today) return { b: D.slots.some((x) => phase(x) === "past") ? T("오늘 일정이 끝났어요", "Done for today") : T("아직 시작 전이에요", "Not started yet"), s: T(title + " " + fmt(f.start) + " 시작", "Starts " + title + ", " + fmt(f.start)) };
    const wait = f.start - now.min, span = wait >= 60 ? T(Math.floor(wait / 60) + "시간 " + (wait % 60 ? Math.floor(wait % 60) + "분" : ""), Math.floor(wait / 60) + " h " + (wait % 60 ? Math.floor(wait % 60) + " min" : "")).trim() : T(Math.ceil(wait) + "분", Math.ceil(wait) + " min");
    return { b: first ? T("곧 시작해요", "Starting soon") : T("쉬는 시간이에요", "On a break"), s: T(fmt(f.start) + " 시작, " + span + " 남았어요", "Starts at " + fmt(f.start) + ", in " + span) };
  }
  function nav(sl, f) {
    const ph = phase(sl), day = D.days[sl.day] || {}, more = D.events.length > 1;
    return '<div class="seg">' + (D.days.length > 1 ? D.days.map((d, j) => btn(esc(d.short || d.title), "day", { c: "d", p: j === sl.day, d: { v: j } })).join("") : "") + "</div>"
      + icon("", "go", T("이전 라운드", "Earlier"), { d: { v: sl.k - 1 }, off: !sl.k })
      + btn('<span class="day">' + esc(day.short || "") + "</span><b>" + fmt(sl.start) + "</b><span>" + { now: T("지금", "Now"), past: T("지난 시간", "Past"), next: T("예정", "Coming up") }[ph] + "</span>", "open", { c: "t", d: { type: "time" }, l: T("시간 고르기", "Pick a time") })
      + icon("r", "go", T("다음 라운드", "Later"), { d: { v: sl.k + 1 }, off: sl.k + 1 >= D.slots.length })
      + '<div class="end">' + (sl !== f ? btn(T("지금으로", "Back to now"), "go", { c: "link", d: { v: f.k } }) : "")
      + (more ? btn(esc(D.eventName), "open", { c: "link wideonly", d: { type: "events" }, l: T("행사 바꾸기", "Change event") }) : '<small class="wideonly">' + esc(D.eventName) + "</small>") + "</div>";
  }
  function table(sl) {
    const next = D.slots[sl.k + 1] && D.slots[sl.k + 1].day === sl.day ? D.slots[sl.k + 1] : null, here = phase(sl) === "now", now = clock(), rows = [];
    const n = Math.max(D.tables, ...S.meetings.filter((m) => m.k === sl.k).map((m) => m.table));
    for (let t = 1; t <= n; t++) rows.push(row(t, sl, next));
    return '<div class="table"><div class="meter' + (here ? "" : " no") + '"><i style="width:' + (here ? Math.round((now.min - sl.start) / (sl.end - sl.start) * 100) : 0) + '%"></i></div>'
      + '<ul class="rows"><li class="row th" aria-hidden="true"><span class="n">#</span><span>' + fmt(sl.start) + "</span><span>" + (next ? T("다음 ", "Next ") + fmt(next.start) : "") + "</span><span></span></li>" + rows.join("") + "</ul>"
      + '<p class="foot" role="status">' + (practice ? T("연습 중이라 아무것도 저장되지 않아요. ", "Practice: nothing is saved. ") : D.ro ? "" : queue.length ? T("저장하는 중이에요.", "Saving.") : T("모두 저장됐어요. ", "Everything is saved. ")) + (queue.length ? "" : phase(sl) === "past" ? T("시간이 지난 미팅은 완료로 세요. 안 온 곳은 노쇼를 눌러 주세요.", "Meetings whose time is over count as done. Press No-show where somebody did not come.") : T("이름을 누르면 연락처와 하루 일정이 나와요.", "Press a name for contacts and the day's meetings.")) + "</p></div>";
  }

  // ---------------- finding somebody ----------------
  function where(sd, n) {          // now, or next, or that the day is over for them
    const f = focus(), l = R.of(S, sd, n).filter((m) => D.slots[m.k].day === f.day), a = l.find((m) => phase(D.slots[m.k]) === "now"), b = l.find((m) => phase(D.slots[m.k]) === "next");
    const say = (m) => tb(m.table) + " · " + nick(R.other(sd), m[R.other(sd)]);
    return { now: a, next: b, text: a ? (status(a) === NS ? T("지금 노쇼, ", "No-show now, ") : T("지금 ", "Now ")) + say(a) : b ? T("다음 ", "Next ") + fmt(D.slots[b.k].start) + " " + say(b) : T("오늘 남은 미팅 없음", "Nothing more today") };
  }
  function hits(q) {
    const r = R.find(D, q), out = [], top = r.hits[0], sure = top && (r.hits.length === 1 || top.score > r.hits[1].score || r.want), w = top && where(top.side, top.name), name = top && nick(top.side, top.name);
    let quick = "";
    if (r.want && sure && live()) {
      const m = w.now || (r.want === "miss" && w.next), at = m && fmt(D.slots[m.k].start), v = m && at + " " + tb(m.table) + " · " + esc(nick(R.other(top.side), m[R.other(top.side)])), day = focus().day;
      const more = D.slots.some((x) => x.day === day && phase(x) !== "past" && (S.av[top.side][top.name] || "")[x.k] === "1");       // it has not been taken out already
      const act = r.want === "away" ? more && [T(jo(name, "은", "는") + " 오늘 더 못 와요", name + " can't come any more today"), T("남은 미팅과 빈자리를 정리해요", "Sort out the meetings left"), T("정리하기", "Go on"), { type: "away", sd: top.side, n: top.name, day: day }]
        : !m ? null : r.want === "miss" ? [w.now ? T(jo(name, "이", "가") + " 안 왔어요", name + " did not come") : T(jo(name, "이", "가") + " " + at + "에 못 와요", name + " can't come at " + at), v, T("대신할 곳 찾기", "Find a stand-in"), { v: m.id, sd: top.side }, "missing"]
          : [T(name + " 미팅이 끝났어요", name + " is done"), v, T("완료", "Done"), { id: m.id }, "done"];
      if (act) quick = '<div class="quick"><div><b>' + esc(act[0]) + "</b><small>" + act[1] + "</small></div>" + btn(act[2], act[4] || "open", { c: "b pri", d: act[3] }) + "</div>";
    }
    if (r.table) { const m = S.meetings.find((x) => x.k === round().k && x.table === r.table); if (m) out.push("<li>" + btn('<div class="pair">' + pair(m, { more: fmt(round().start) + " " + tb(r.table) }) + '</div><i class="chev"></i>', "open", { c: "hit", d: { type: "meet", id: m.id } }) + "</li>"); }
    r.hits.slice(0, 12).forEach((h) => {
      const c = contact(h.side, h.name), who = h.score === 1 ? (c.contact || D.co[h.side][h.name].who || "") + " · " : "";
      out.push("<li>" + btn('<div class="pair"><b>' + full(h.side, h.name) + "</b><small>" + esc(who + where(h.side, h.name).text) + '</small></div><i class="chev"></i>', "open", { c: "hit", d: { type: "co", sd: h.side, n: h.name } }) + "</li>");
    });
    return quick + (out.length ? '<ul class="hits">' + out.join("") + "</ul>" : '<div class="none"><b>' + T("찾는 곳이 없어요", "Nothing found") + "</b>" + T("회사 이름이나 담당자 이름의 한 부분만 적어 보세요.", "Try part of a company's or a person's name.") + "</div>");
  }

  // ---------------- sheets ----------------
  const head = (h, p) => '<div class="sh">' + (stack.length > 1 ? icon("back", "back", T("뒤로", "Back")) : "") + "<div><h2>" + h + "</h2>" + (p ? "<p>" + p + "</p>" : "") + "</div>" + icon("x", "close", T("닫기", "Close")) + "</div>";
  const when = (sl) => (sl.day !== focus().day ? esc(dayOf(sl.day)) + " " : "") + fmt(sl.start);
  const sitting = (seat) => S.meetings.find((m) => m.k === seat.k && m.table === seat.table && S.statuses[m.id] !== NS);      // this seat is not open (any more)
  const seatOf = (v) => { const k = +v.k, t = +v.t; return openings().find((x) => x.k === k && x.table === t) || { k: k, table: t, keep: {} }; };
  function why(c, more) {
    const l = [];
    if (c.pull) { const w = when(D.slots[c.pull.k]); l.push(c.back ? T(w + " 미팅과 시간을 바꿔요", "Trades times with " + w) : T(w + " 미팅을 당겨 와요. 그 자리는 비어요", "Moves up from " + w + ", which opens that seat")); }
    if (c.shy) l.push(T("오늘 안 온 적이 있어요", "Missed a meeting today"));
    if (c.pref) l.push(T("선호 분야가 맞아요", "Fits what they look for"));
    if (c.wait) l.push(T("만나기로 했던 사이예요", "They were meant to meet"));
    if (c.pri) l.push(T("우선 기업", "Priority")); else if (c.few) l.push(T("미팅이 적은 편이에요", "Has fewer meetings"));
    if (more && !c.pull) l.push(c.next != null ? T("다음 미팅 " + fmt(D.slots[c.next].start), "Next meeting " + fmt(D.slots[c.next].start)) : T("오늘 남은 미팅 없음", "Nothing more today"));
    return esc(l.slice(0, 2).join(" · "));
  }
  const nameOf = (c) => (c.side ? full(c.side, c.who) : full("startup", c.startup) + " + " + esc(nick("host", c.host)));
  const SHEET = {
    // who is missing at this table
    who: (v) => {
      const m = meet(v.id); if (!m) return "";
      const b = (sd) => btn(full(sd, m[sd]).replace("<i>", "<small>").replace("</i>", "</small>"), "missing", { d: { v: m.id, sd: sd } });
      return head(T("누가 안 왔나요?", "Who is missing?"), fmt(D.slots[m.k].start) + " " + tb(m.table)) + '<div class="big">' + b("startup") + b("host") + btn(T("둘 다 안 왔어요", "Both are missing"), "missing", { c: "b full", d: { v: m.id, sd: "b" } }) + "</div>"
        + '<div class="ends">' + btn(T("잘못 눌렀어요", "Pressed by mistake"), "miss", { c: "link", d: { id: m.id } }) + "</div>";
    },
    // who takes this seat
    seat: (v) => {
      const seat = seatOf(v), sl = D.slots[seat.k], cur = sitting(seat);
      if (cur) return head(T("이 자리는 이제 비어 있지 않아요", "This seat is not open any more"), when(sl) + " " + tb(seat.table)) + '<div class="co"><div class="pair">' + pair(cur) + "</div></div>"
        + '<div class="sec"><p>' + T("다른 기기에서 먼저 기록했어요. ", "Another device recorded it first. ") + (status(cur) === "Done" ? T("완료로 되어 있어요.", "It is marked done.") : T("미팅이 들어 있어요.", "There is a meeting in it.")) + "</p></div>";
      const l = v.list = R.cands(D, S, seat), m = seat.mid && (meet(seat.mid) || S.parked.find((p) => p.id === seat.mid)), sd = m && (S.absent[m.id] === "h" ? "host" : S.absent[m.id] === "s" ? "startup" : ""), kept = Object.keys(seat.keep || {})[0];
      const rest = sd && sl.day === focus().day ? R.of(S, sd, m[sd]).filter((x) => x.k > sl.k && D.slots[x.k].day === sl.day && S.statuses[x.id] !== NS).length : 0, max = v.all ? 40 : 3;
      return head(m && kept ? T(esc(nick(sd, m[sd])) + " 대신 누가 들어갈까요?", "Who steps in for " + esc(m[sd]) + "?") : T("누가 앉을까요?", "Who sits here?"), when(sl) + " " + tb(seat.table) + (kept ? " · " + T(esc(jo(nick(kept, seat.keep[kept]), "과", "와")) + " 만나요", "meets " + esc(seat.keep[kept])) : ""))
        + (l.length ? "<div>" + l.slice(0, max).map((c, i) => (c.pull && !(l[i - 1] || {}).pull ? '<p class="cap">' + T((i ? "나중" : "새로 만날 곳이 없어서, 나중") + " 미팅과 시간을 바꾸는 방법이에요.", i ? "Or trade times with a later meeting." : "Nobody new is free, so these trade times with a later meeting.") + "</p>" : "")
            + '<div class="cand"><div class="pair"><b>' + nameOf(c) + "</b><small>" + why(c, true) + "</small></div>" + btn(T("넣기", "Put in"), "put", { c: i ? "b go" : "b pri", d: { i: i }, l: c.who + " " + T("넣기", "Put in") }) + "</div>").join("") + "</div>"
          : '<div class="none"><b>' + T("지금 들어갈 수 있는 곳이 없어요", "Nobody is free right now") + "</b>" + T("비워 두고 다음 라운드를 준비하세요.", "Leave it open and get the next round ready.") + "</div>")
        + '<div class="ends">' + (l.length > max ? btn(T((l.length - max) + "곳 더 보기", (l.length - max) + " more"), "all", { c: "link" }) : "") + btn(T("비워 두기", "Leave it open"), "leave", { c: "link dim", d: { k: seat.k, t: seat.table } }) + "</div>"
        + (rest ? '<div class="sec"><div class="cand"><div class="pair"><b>' + T(esc(jo(nick(sd, m[sd]), "은", "는")) + " 오늘 " + rest + "건이 더 있어요", esc(m[sd]) + " has " + rest + " more today") + "</b><small>" + T("오늘 더 못 오면 한 번에 정리할 수 있어요", "If they are gone for the day, sort them out at once") + "</small></div>" + btn(T("모두 빼기", "Take out"), "open", { d: { type: "away", sd: sd, n: m[sd], day: sl.day } }) + "</div></div>" : "");
    },
    // several open seats at once
    fill: (v) => {
      const l = openings().filter((x) => D.slots[x.k].day === focus().day); v.plan = R.plan(D, R.copy(S), l);
      const n = v.plan.filter((x) => x.c).length;
      return head(T("빈자리 " + l.length + "개", openSeats(l.length)), n ? T("이렇게 채우면 어떨까요? 한 줄을 누르면 다른 곳도 고를 수 있어요.", "A suggestion. Press a line to pick somebody else.") : T("지금은 들어갈 수 있는 곳이 없어요.", "Nobody is free for these."))
        + '<ul class="lines">' + v.plan.map((x) => plan(x, "seat")).join("") + "</ul>" + (n ? "<br>" + btn(T(n + "자리 모두 채우기", "Fill " + n), "fillall", { c: "b pri wide" }) : "")
        + '<div class="ends">' + btn(T("모두 비워 두기", "Leave them open"), "leaveall", { c: "link dim" }) + "</div>";
    },
    // a company leaves for the day, or cannot come on a day that is still ahead
    away: (v) => {
      const sd = v.sd, day = +v.day, now = clock(), today = (D.days[day] || {}).date === now.date, name = nick(sd, v.n), st = R.copy(S); v.skip = v.skip || {};
      const cur = today && D.slots.find((x) => x.day === day && phase(x) === "now"), m0 = cur && R.of(S, sd, v.n).find((m) => m.k === cur.k), held = m0 && (v.skip[m0.id] || S.statuses[m0.id] === "Done");
      const nextK = D.slots.find((x) => x.day === day && phase(x) === "next"), first = today ? (cur && !held ? cur.k : nextK ? nextK.k : null) : null;
      const out = today && first == null ? [] : R.leave(D, st, sd, v.n, day, today ? first : null, v.skip), seats = out.map((m) => ({ k: m.k, table: m.table, mid: m.id, keep: R.keepOf(D, st, m, m.k) }));
      v.bare = R.copy(st); v.plan = R.plan(D, st, seats); v.full = st; v.off = today && first == null ? [] : [[sd[0], v.n, day, today ? D.slots[first].start : null, 1]]; v.count = out.length;
      const n = v.plan.filter((x) => x.c).length;
      return head(today ? T(esc(jo(name, "은", "는")) + " 오늘 더 못 와요", esc(v.n) + " is gone for today") : T(esc(jo(name, "은", "는")) + " " + esc(dayOf(day)) + "에 못 와요", esc(v.n) + " can't come on " + esc(dayOf(day))),
        out.length ? T("미팅 " + out.length + "건을 빼고, 빈자리에 다른 팀을 넣어요.", "Takes out " + out.length + " meetings and puts others in the seats.") : T("빠지는 미팅은 없어요. 앞으로 이 시간에는 미팅을 잡지 않아요.", "No meetings to take out. None will be planned for this time."))
        + (out.length ? '<ul class="lines">' + v.plan.map((x) => plan(x, "", m0 && x.seat.mid === m0.id && S.statuses[m0.id] !== NS ? btn(T("이건 했어요", "This one happened"), "held", { c: "link", d: { id: m0.id } }) : "", sd)).join("") + "</ul>" : "") + "<br>"
        + (n ? btn(n < out.length ? T("빼고 " + n + "자리 채우기", "Take out and fill " + n) : T("빼고 모두 채우기", "Take out and fill all"), "goaway", { c: "b pri wide", d: { full: 1 } }) + '<div class="ends">' + btn(T("빼기만 하기", "Only take out"), "goaway", { c: "link" }) + "</div>"
          : btn(out.length ? T("미팅 빼기", "Take them out") : T("그렇게 적기", "Note it"), "goaway", { c: "b pri wide" }));
    },
    // one meeting: both sides, how it went
    meet: (v) => {
      const m = meet(v.id); if (!m) return "";
      const sl = D.slots[m.k], side = (sd) => { const c = contact(sd, m[sd]), x = D.co[sd][m[sd]] || {}, who = [c.contact || x.who, sd === "host" ? c.title || x.kind : x.tags].filter(Boolean).join(" · ");
        return '<div class="co">' + btn('<div class="pair"><b' + (gone(m, sd) ? ' class="gone"' : "") + ">" + full(sd, m[sd]) + "</b><small>" + esc(who || T("담당자 정보 없음", "No contact saved")) + '</small></div><i class="chev"></i>', "open", { d: { type: "co", sd: sd, n: m[sd] }, c: "" }) + (window.BizContact ? BizContact.small(ctx(m), sd, { mid: m.id }) : "") + "</div>"; };
      return head(when(sl) + " " + tb(m.table), T(STATE[status(m)][0], STATE[status(m)][1])) + side("startup") + side("host") + (live() ? '<div class="sec"><div class="pills">' + acts(m, true) + "</div></div>" : "") + (outs(m).length ? '<div class="sec"><p>' + T("성과", "Results") + ": " + esc(outs(m).join(", ")) + "</p></div>" : "");
    },
    res: (v) => {
      const m = meet(v.id); if (!m) return "";
      const p = esc(nick("startup", m.startup)) + " · " + esc(nick("host", m.host));
      if (!D.linked && !practice) return head(T("성과를 적으려면 연결이 필요해요", "Results need a program"), T("프로그램의 개요 탭에서 이 비즈매칭 일정을 골라 주세요.", "Pick this matching event on the program's Overview tab."));
      return head(T("어떤 성과가 있었나요?", "What came of it?"), p) + '<div class="pills">' + D.types.map((t) => btn(esc(t[1]), "out", { c: "b ok", p: S.outs.some((o) => o[0] === m.id && o[1] === t[0]), d: { id: m.id, v: t[0] } })).join("") + "</div>"
        + '<div class="sec"><p>' + T("누르면 바로 저장되고, 프로그램의 성과 기록과 보고서에 들어가요.", "Saved at once, and counted in the program's results and reports.") + "</p></div>";
    },
    // one company: where it is, its days, its meetings
    co: (v) => {
      const sd = v.sd, n = v.n, x = D.co[sd][n] || {}, c = contact(sd, n), o = R.other(sd), w = where(sd, n), l = R.of(S, sd, n), f = focus(), today = (D.days[f.day] || {}).date === clock().date, cur = w.now || w.next;
      const info = [sd === "host" ? x.kind : x.tags, c.contact || x.who, c.title].filter(Boolean).join(" · "), avail = (d) => D.slots.some((z) => z.day === d && (S.av[sd][n] || "")[z.k] === "1");
      const line = (m) => { const z = D.slots[m.k], s = status(m); return '<li class="' + (phase(z) === "now" ? "now" : "") + '"><time>' + fmt(z.start) + "</time>" + btn("<b" + (gone(m, o) ? ' class="gone"' : "") + ">" + full(o, m[o]) + "</b>", "open", { c: "pair", d: { type: "meet", id: m.id } }) + '<span class="r">' + (s === "Scheduled" ? esc(tb(m.table)) : word(s)) + "</span></li>"; };
      const days = D.days.map((d, i) => { const q = l.filter((m) => D.slots[m.k].day === i), key = "d" + i + sd + n, on = folds[key] === undefined ? i === f.day : folds[key];
        return btn(esc(d.title) + "<small>" + (q.length ? T(q.length + "건", q.length + " meetings") : avail(i) ? T("미팅 없음", "No meetings") : T("안 와요", "Not coming")) + "</small>", "fold", { c: "fold", x: on, d: { v: key, on: on ? 1 : "" } }) + (on ? '<ul class="lines">' + q.map(line).join("") + "</ul>" : ""); }).join("");
      return head(full(sd, n), esc(info)) + (cur ? '<div class="co">' + btn('<div class="pair"><b>' + (w.now ? T("지금 ", "Now ") : T("다음 ", "Next ") + fmt(D.slots[cur.k].start) + " ") + esc(tb(cur.table)) + "</b><small>" + esc(nick(o, cur[o])) + '</small></div><i class="chev"></i>', "open", { c: "", d: { type: "meet", id: cur.id } }) : '<div class="co"><div class="pair"><b>' + (today ? T("오늘 남은 미팅이 없어요", "Nothing more today") : T("이날 미팅이 없어요", "No meetings that day")) + "</b></div>")
        + (live() && today && (w.now || w.next) ? '<div class="pills">' + (w.now && status(w.now) === "Ongoing" ? btn(T("지금 안 왔어요", "Not here now"), "missing", { c: "b red", d: { v: w.now.id, sd: sd } }) : "") + btn(T("오늘 더 못 와요", "Gone for today"), "open", { c: "b red", d: { type: "away", sd: sd, n: n, day: f.day } }) + "</div>" : "") + "</div>"
        + (cur && window.BizContact ? '<div class="co">' + BizContact.small(ctx(cur), sd, { mid: cur.id }) + "</div>" : "")
        + (live() && D.days.length > 1 ? '<div class="sec"><h3>' + T("오는 날", "Days here") + "</h3><p>" + T("못 오는 날을 누르면 그날 미팅을 정리해요.", "Press a day they can't come, and its meetings are sorted out.") + '</p><div class="days">' + D.days.map((d, i) => btn(esc(d.short || d.title), "daytoggle", { p: avail(i), d: { sd: sd, n: n, v: i }, off: (d.date && d.date < clock().date) || (i === f.day && today) })).join("") + "</div></div>" : "")
        + '<div class="sec"><h3>' + T("일정", "Meetings") + " <small>" + T(l.length + "건", l.length) + "</small><span>" + (l.length ? btn(T("복사", "Copy"), "copylist", { c: "link", d: { sd: sd, n: n } }) + btn(T("캘린더 파일", "Calendar file"), "ics", { c: "link", d: { sd: sd, n: n } }) : "") + "</span></h3>" + days + "</div>";
    },
    // what was changed here, and who has to hear about it
    tell: () => {
      const now = clock(), how = (t) => { const w = t.was || {}; return { new: T("새 미팅", "New"), cancel: T("취소", "Cancelled") }[t.type] || [w.other ? T("전에는 " + nick(R.other(t.side), w.other), "was " + w.other) : "", w.k === undefined ? "" : T(when(D.slots[w.k]) + "에서 옮김", "moved from " + when(D.slots[w.k]))].filter(Boolean).join(", "); };
      const line = (t, x) => "<small>" + esc([when(D.slots[x.k]) + (x.type === "cancel" ? "" : " " + tb(x.table)), nick(R.other(t.side), R.split(x.id)[R.other(t.side)]), how(Object.assign({ side: t.side }, x))].join(" · ")) + "</small>";
      const item = (e, t, i) => '<div class="co"><div class="pair"><b>' + full(t.side, t.name) + "</b>" + t.items.map((x) => line(t, x)).join("") + "</div>"
          + (t.told ? '<div class="pills">' + '<span class="dot" style="--c:#34A562">' + T("알렸어요", "Told") + "</span>" + btn(T("다시", "Again"), "retell", { c: "link", d: { e: e.id, i: i } }) + "</div>" : window.BizContact ? BizContact.small(tellCtx(t, now), t.side, { e: e.id, i: i }) : "") + "</div>";
      const ago = (e) => { const m = Math.round((Date.now() - e.at) / 60000); return m < 1 ? T("방금", "just now") : m < 60 ? T(m + "분 전", m + " min ago") : T(Math.round(m / 60) + "시간 전", Math.round(m / 60) + " h ago"); };
      const first = (e) => Math.min(...e.tell.filter((t) => !t.told).map((t) => t.items[0].k), Infinity), list = log.slice().sort((a, b) => (first(a) === first(b) ? 0 : first(a) - first(b)));      // the next meeting on top, what is told below
      return head(T("바꾼 미팅", "Changes"), pending() ? T("아직 알리지 않은 곳이 " + pending() + "곳 있어요.", pending() + " still have to be told.") : T("이 기기에서 바꾼 미팅이에요.", "Made on this device."))
        + (list.length ? list.map((e, j) => '<div' + (j ? ' class="sec"' : "") + '><div class="cand"><div class="pair"><b>' + esc(e.text) + "</b><small>" + ago(e) + "</small></div>" + (live() && !remade(e) ? btn(T("되돌리기", "Undo"), "undo", { d: { v: e.id } }) : "") + "</div>" + e.tell.map((t, i) => item(e, t, i)).join("") + "</div>").join("")
          : '<div class="none">' + T("아직 바꾼 미팅이 없어요.", "Nothing has been changed yet.") + "</div>");
    },
    time: (v) => {
      const day = v.day === undefined ? round().day : +v.day, open = new Set(openings().map((x) => x.k));
      return head(T("시간 고르기", "Pick a time")) + (D.days.length > 1 ? '<div class="days">' + D.days.map((d, i) => btn(esc(d.short || d.title), "timeday", { c: "b", p: i === day ? true : undefined, d: { v: i } })).join("") + "</div>" : "")
        + '<div class="times">' + D.slots.filter((x) => x.day === day).map((x) => btn(fmt(x.start), "go", { c: "b" + (phase(x) === "past" ? " past" : "") + (open.has(x.k) ? " open" : ""), p: x === round() ? true : undefined, d: { v: x.k } })).join("") + "</div>";
    },
    events: () => head(T("행사 바꾸기", "Change event")) + '<ul class="hits menu" style="padding:0;margin:0">' + D.events.map((e) => "<li>" + btn('<div class="pair"><b>' + esc(e[1]) + "</b></div>" + (e[0] === D.ev ? word("Ongoing").replace(/>[^<]*</, ">" + T("보는 중", "Open") + "<") : '<i class="chev"></i>'), "event", { c: "hit", d: { id: e[0] } }) + "</li>").join("") + "</ul>",
    more: () => { const li = (h, p, act, d) => "<li>" + btn('<div class="pair"><b>' + h + "</b><small>" + p + '</small></div><i class="chev"></i>', act, { c: "hit", d: d }) + "</li>";
      return head(esc(D.eventName)) + '<ul class="hits menu" style="padding:0;margin:0">' + (practice ? "" : li(T("현장 연습", "Practice"), T("행사 날처럼 눌러 봐요. 기록은 남지 않아요", "Try the day out. Nothing is saved"), "practice")) + li(T("바꾼 미팅", "Changes"), T("되돌리기와 알릴 곳", "Undo, and who to tell"), "open", { type: "tell" })
        + li(T("전광판", "Hall board"), T("지금과 다음 미팅을 큰 글씨로 띄워요", "Now and next in large letters"), "wall") + (D.events.length > 1 ? li(T("행사 바꾸기", "Change event"), T(D.events.length + "개가 있어요", D.events.length + " events"), "open", { type: "events" }) : "")
        + D.doors.map((x) => li(T("게스트 체크인", "Guest check-in"), esc([x[2], x[1]].filter(Boolean).join(" ")), "door", { id: x[0] })).join("") + "</ul>"; },
  };
  function plan(x, tap, extra, miss) {        // one line: the seat, who was to sit there, who comes instead
    const sl = D.slots[x.seat.k], m = x.seat.mid ? R.split(x.seat.mid) : null, sd = miss || (S.absent[x.seat.mid] === "h" ? "host" : "startup"), stay = m && Object.keys(x.seat.keep || {}).length ? m[R.other(sd)] : "";
    const to = x.c ? '<small class="to">' + (stay && x.c.side ? esc(nick(x.c.side, x.c.who)) : esc(nick("startup", x.c.startup) + " + " + nick("host", x.c.host))) + " " + T("넣기", "steps in") + "</small>" : "<small>" + T("대신할 곳이 없어 비워 둬요", "Nobody is free, stays open") + "</small>";
    const mid = "<b>" + (stay ? esc(nick(R.other(sd), stay)) : m ? esc(nick("startup", m.startup) + ", " + nick("host", m.host)) : tb(x.seat.table)) + "</b>" + to + (x.c && why(x.c) ? "<small>" + why(x.c) + "</small>" : "");
    return "<li><time>" + fmt(sl.start) + "</time>" + (tap ? btn(mid, "open", { c: "pair", d: { type: tap, k: x.seat.k, t: x.seat.table } }) : '<div class="pair">' + mid + "</div>") + '<span class="r">' + (extra || esc(tb(x.seat.table))) + "</span></li>";
  }
  const dated = (k) => Object.assign({ date: (D.days[D.slots[k].day] || {}).date }, D.slots[k]);
  const ctx = (m) => ({ m: m, slot: dated(m.k), data: D, dry: !!practice });
  function tellCtx(t, now) {               // what has changed for one company: one change, or several in one text
    const one = (x) => ({ m: Object.assign({ id: x.id, k: x.k, table: x.table }, R.split(x.id)), slot: dated(x.k), soon: dated(x.k).date === now.date && D.slots[x.k].start - now.min < 15,
      change: { type: x.type, was: { other: (x.was || {}).other, slot: (x.was || {}).k === undefined ? null : dated(x.was.k) } } });
    const l = t.items.map(one);
    return Object.assign({ data: D, dry: !!practice }, l[0], l.length > 1 ? { group: l } : {});
  }
  function wallView() {
    const f = focus(), next = D.slots[f.k + 1] && D.slots[f.k + 1].day === f.day ? D.slots[f.k + 1] : null, h = headline(f);
    const cell = (sl, t, c) => { const m = sl && S.meetings.find((x) => x.k === sl.k && x.table === t && S.statuses[x.id] !== NS); return '<div class="' + (c || "") + '">' + (m ? "<b>" + esc(nick("startup", m.startup)) + "</b><span>" + esc(m.host) + "</span>" : "") + "</div>"; };
    let out = '<div class="h"><time>' + fmt(clock().min) + "</time><div><b>" + esc(D.eventName) + "</b><br><small>" + esc(h.hot ? (D.days[f.day] || {}).title : h.s) + "</small></div>" + btn(T("닫기", "Close"), "wall") + '</div><div class="w th"><span>' + esc(D.names.table) + "</span><span>" + (phase(f) === "now" ? T("지금 ", "Now ") : T("다음 ", "Next ")) + fmt(f.start) + "</span><span>" + (next ? T("다음 ", "Next ") + fmt(next.start) : "") + "</span></div>";
    for (let t = 1; t <= D.tables; t++) out += '<div class="w"><span class="no">' + t + "</span>" + cell(f, t) + cell(next, t, "nxt") + "</div>";
    return out;
  }

  // ---------------- drawing: only what changed ----------------
  function put(id, html) {
    if (shown[id] === html) return false;
    const el = $(id), a = document.activeElement, d = el.contains(a) && a.dataset && a.dataset.act ? Object.assign({}, a.dataset) : null;
    el.innerHTML = shown[id] = html;
    if (d) { const b = Array.from(el.querySelectorAll("[data-act]")).find((x) => Object.keys(d).every((k) => x.dataset[k] === d[k])); if (b) b.focus({ preventScroll: true }); }
    return true;
  }
  let sheetKey = "";
  function draw() {
    if (!D || !D.slots.length) return;
    const f = focus(), sl = round(), h = headline(f), q = $("q").value.trim(), n = pending(), today = (D.days[f.day] || {}).date === clock().date;
    put("bars", bars());
    put("clock", today ? fmt(clock().min) : "");
    put("say", "<b>" + esc(h.b) + "</b><small>" + esc(h.s) + "</small>"); $("say").className = h.hot ? "hot" : ""; $("say").disabled = !h.hot; $("say").style.opacity = 1; $("say").style.gridColumn = today ? "" : "1/3";
    put("links", (n ? btn(T("알릴 곳 " + n, "Tell " + n), "open", { c: "b go", d: { type: "tell" } }) : "") + (!today && !practice ? btn(T("현장 연습", "Practice"), "practice") : "") + icon("f m", "open", T("더 보기", "More"), { d: { type: "more" } }));
    put("nav", nav(sl, f));
    $("q").placeholder = T("회사나 사람, 또는 \"메디키 안 옴\"", 'Name, or "MediKey no-show"'); $("clear").hidden = !q; $("clear").setAttribute("aria-label", T("지우기", "Clear"));
    if (put("main", q ? hits(q) : table(sl)) && shown.at !== sl.k + "|" + !!q) { $("main").scrollTop = 0; shown.at = sl.k + "|" + !!q; }
    const top = stack[stack.length - 1], html = top ? SHEET[top.type](top) : "", key = top ? stack.length + top.type + (top.id || "") + (top.n || "") + (top.k || "") : "";
    if (top && !html) { stack = []; draw(); return; }       // the meeting it was about has gone
    if (!(BizContact_typing() && key === sheetKey)) {
      const el = $("sheet"), page = $("page"), y = key === sheetKey ? page.scrollTop : 0;
      document.body.classList.toggle("on", !!key); put("page", html); page.scrollTop = y;
      if (key !== sheetKey) { el.classList.remove("in"); void el.offsetWidth; if (key && !sheetKey) el.classList.add("in"); if (key) el.focus({ preventScroll: true }); }
      sheetKey = key; opened(!!key || wall);
      try { window.parent.document.documentElement.classList.toggle("floor-sheet", !!key); } catch (x) { /* another site's page around it */ }       // the page's own bar dims with the rest
    }
    if (toast && Date.now() > toast.until) toast = null;
    const e = toast && toast.id && log.find((x) => x.id === toast.id), u = e ? e.tell.filter((t) => !t.told).length : 0;
    put("toast", toast ? '<span data-act="hush">' + esc(toast.text) + "</span>" + (u && !(top && top.type === "tell") ? btn(T("알리기 " + u, "Tell " + u), "open", { c: "", d: { type: "tell" } }) : "") + (e ? btn(T("되돌리기", "Undo"), "undo", { c: "", d: { v: e.id } }) : toast.back ? btn(T("되돌리기", "Undo"), "unback", { c: "" }) : "") : "");
    put("wall", wall ? wallView() : "");
  }
  const BizContact_typing = () => !!(window.BizContact && BizContact.typing());

  // ---------------- what a press does ----------------
  const close = () => { stack = []; };
  const set = (id, v, ab) => { const st = R.copy(S); if (v) st.statuses[id] = v; else delete st.statuses[id]; if (ab) st.absent[id] = ab; else delete st.absent[id]; return R.diff(S, st); };
  function download(name, text, type) { const a = document.createElement("a"), u = URL.createObjectURL(new Blob([text], { type: type })); a.href = u; a.download = name; document.body.appendChild(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(u), 4000); }
  function listText(sd, n) {               // a company's meetings as a message: Korean for a company with a Korean name
    const k = !!contact(sd, n).kr || /[\uac00-\ud7a3]/.test(n), o = R.other(sd), l = R.of(S, sd, n).filter((m) => S.statuses[m.id] !== NS), t = /^table$/i.test(D.names.table) || D.names.table === "테이블" ? (k ? "테이블" : "Table") : D.names.table;
    const title = (d) => { const x = (D.days[d] || {}).date, p = (x || "").split("-").map(Number); if (p.length < 3) return (D.days[d] || {}).title || ""; const z = new Date(Date.UTC(p[0], p[1] - 1, p[2])); return k ? p[1] + "월 " + p[2] + "일(" + "일월화수목금토"[z.getUTCDay()] + ")" : new Intl.DateTimeFormat("en-US", { timeZone: "UTC", weekday: "short", month: "short", day: "numeric" }).format(z); };
    const out = [(k ? contact(sd, n).kr || n : n) + (k ? " 1:1 미팅 일정 (" : ", 1:1 meetings (") + D.eventName + ")"]; let day = -1;
    l.forEach((m) => { const z = D.slots[m.k], c = contact(o, m[o]); if (z.day !== day) { day = z.day; out.push("", title(day)); } out.push(fmt(z.start) + "-" + fmt(z.end) + "  " + t + " " + m.table + "  " + ((k && c.kr) || m[o]) + (c.contact ? " (" + c.contact + ")" : "")); });
    return out.concat("", k ? "모두 현지 시간이에요. 시작 5분 전까지 자리로 와 주세요." : "All times are local. Please come to the table 5 minutes early.").join("\n");
  }
  function copy(text, done) {
    const old = () => { const a = document.createElement("textarea"); a.value = text; a.style.cssText = "position:fixed;top:0;opacity:0"; document.body.appendChild(a); a.select(); let ok = false; try { ok = document.execCommand("copy"); } catch (e) { /* not allowed */ } a.remove(); return ok; };
    (navigator.clipboard && navigator.clipboard.writeText ? navigator.clipboard.writeText(text).then(() => true, old) : Promise.resolve(old())).then((ok) => { note(ok ? done : T("복사하지 못했어요.", "Could not copy.")); draw(); });
  }
  const seatText = (seat) => fmt(D.slots[seat.k].start) + " " + tb(seat.table);
  const A = {
    go: (v) => { const x = D.slots[+v.v]; if (!x) return; at = x === focus() ? null : x.k; close(); },
    day: (v) => { const d = +v.v, f = focus(); at = f.day === d ? null : (D.slots.find((x) => x.day === d) || {}).k; },
    timeday: (v) => { stack[stack.length - 1].day = +v.v; },
    open: (v) => { stack.push(Object.assign({}, v)); toast = null; },
    back: () => { stack.pop(); }, close: close, hush: () => { toast = null; },
    all: () => { stack[stack.length - 1].all = true; },
    clear: () => { $("q").value = ""; $("q").focus(); },
    hot: () => { const o = headline(focus()).open || [], m = o.length === 1 && o[0].mid; if (o.length) stack = [o.length > 1 ? { type: "fill" } : { type: o[0].asked ? "seat" : "who", id: m, k: o[0].k, t: o[0].table }]; },
    // done, and back again: what came of it goes with it
    done: (v) => {
      const m = meet(v.id); if (!m) return; const mine = S.outs.filter((o) => o[0] === m.id), was = S.statuses[m.id], out = (o, on) => step({ t: "outcome", mid: m.id, type: o[1], on: on });
      if (status(m) !== "Done" || !(was || mine.length)) { step(set(m.id, "Done")); return; }        // also when only the clock says so
      mine.forEach((o) => out(o, false)); if (was) step(set(m.id, ""));
      if (mine.length) { note(T("완료와 성과를 지웠어요.", "Done and its results are taken back.")); toast.back = () => { if (was) step(set(m.id, was)); mine.forEach((o) => out(o, true)); }; }
    },
    unback: () => { const f = toast && toast.back; toast = null; if (f) f(); },
    miss: (v) => {
      const m = meet(v.id); if (!m) return; delete left[m.k + "|" + m.table];
      if (S.statuses[m.id] === NS) { step(set(m.id, "")); close(); return; }
      step(set(m.id, NS)); stack = [{ type: "who", id: m.id }];
    },
    missing: (v) => {                       // who is missing is known; next question: who steps in
      const m = meet(v.v); if (!m) return; $("q").value = "";
      step(set(m.id, NS, v.sd[0])); stack = phase(D.slots[m.k]) === "past" ? [] : [{ type: "seat", id: m.id, k: m.k, t: m.table }];
    },
    put: (v) => {
      const top = stack[stack.length - 1], c = (top.list || [])[+v.i], seat = seatOf(top), st = R.copy(S); if (!c || sitting(seat)) return;
      R.put(D, st, seat, c); const name = c.side ? nick(c.side, c.who) : nick("startup", c.startup), hole = c.pull && D.slots[c.pull.k], lost = c.back && nick(c.side, R.split(seat.mid)[c.side]);
      commit(st, { text: c.back ? T(jo(name, "을", "를") + " 넣고, " + jo(lost, "은", "는") + " " + when(hole) + (hole.start % 60 ? "으로" : "로") + " 옮겼어요", name + " is in, and " + lost + " moved to " + when(hole))
        : hole ? T(jo(name, "을", "를") + " 넣었어요. " + when(hole) + " 자리가 비었어요", name + " is in. The seat at " + when(hole) + " is open now")
        : T(seatText(seat) + "에 " + jo(name, "을", "를") + " 넣었어요", name + " is in at " + seatText(seat)) }); close();
      if (practice && !practice.step) practice.step = 1;
      if (hole && !c.back && hole.day === D.slots[seat.k].day) stack = [{ type: "seat", k: hole.k, t: c.pull.table }];   // its own seat is the next question
    },
    leave: (v) => {                         // a seat stays empty: a cancelled one for everybody, a no-show only until its round is over
      const seat = seatOf(v), p = seat.out && S.parked.find((x) => x.id === seat.mid);
      if (p) step({ t: "edit", park: [[p.id, p.day, 0, 0, 0]] }); else left[seat.k + "|" + seat.table] = 1;
      keep(); close();
    },
    leaveall: () => { openings().filter((x) => D.slots[x.k].day === focus().day).forEach((x) => A.leave({ k: x.k, t: x.table })); close(); },
    fillall: () => {
      const l = (stack[stack.length - 1].plan || []).filter((x) => x.c && !sitting(x.seat)), st = R.copy(S); if (!l.length) return;
      l.forEach((x) => R.put(D, st, x.seat, x.c)); commit(st, { text: T("빈자리 " + l.length + "개를 채웠어요", l.length + " seats filled") }); close();
    },
    held: (v) => { stack[stack.length - 1].skip = { [v.id]: 1 }; },
    goaway: (v) => {
      const t = stack[stack.length - 1], n = t.plan.filter((x) => x.c).length, name = nick(t.sd, t.n), today = (D.days[+t.day] || {}).date === clock().date, fill = v.full && n;
      $("q").value = ""; close();
      if (!t.off.length) return;
      commit(v.full ? t.full : t.bare, { off: t.off, missing: { [t.n]: 1 }, text: !t.count ? T(jo(name, "은", "는") + " 못 오는 것으로 적었어요", name + " is noted as away") : T(name + " 미팅 " + t.count + "건을 빼" + (fill ? "고 " + n + "자리를 채웠어요" : "냈어요"), t.count + " meetings of " + name + " taken out" + (fill ? ", " + n + " seats filled" : "")) });
      if (practice && practice.step < 2) practice.step = 2;
    },
    daytoggle: (v) => {
      const d = +v.v, on = D.slots.some((z) => z.day === d && (S.av[v.sd][v.n] || "")[z.k] === "1"), st = R.copy(S);
      if (on) { stack.push({ type: "away", sd: v.sd, n: v.n, day: d }); return; }
      st.av[v.sd][v.n] = Array.from(st.av[v.sd][v.n] || "").map((c, k) => (D.slots[k].day === d ? "1" : c)).join("");
      commit(st, { off: [[v.sd[0], v.n, d, null, 0]], text: T(nick(v.sd, v.n) + ", " + dayOf(d) + "에 다시 와요", v.n + " comes on " + dayOf(d) + " again") });
    },
    out: (v) => step({ t: "outcome", mid: v.id, type: v.v, on: !S.outs.some((o) => o[0] === v.id && o[1] === v.v) }),
    undo: (v) => undo(v.v),
    retell: (v) => { const e = log.find((x) => x.id === v.e); if (e) { e.tell[+v.i].told = false; keep(); } },
    fold: (v) => { folds[v.v] = !v.on; },
    copylist: (v) => copy(listText(v.sd, v.n), T("일정을 복사했어요. 메시지에 붙여넣으세요.", "Copied. Paste it into a message.")),
    ics: (v) => {
      const o = R.other(v.sd), list = R.of(S, v.sd, v.n).filter((m) => S.statuses[m.id] !== NS), k = !!contact(v.sd, v.n).kr, place = (m) => (k ? "테이블 " : "Table ") + m.table;
      download(v.n.replace(/[^\w\uac00-\ud7a3]+/g, "_") + ".ics", R.ics(D, list, v.sd, (m) => { const c = contact(o, m[o]), who = (k && c.kr) || m[o]; return { title: who + ", " + place(m), place: place(m) + ", " + D.eventName, note: [c.contact, c.title, (k && c.introKr) || c.intro].filter(Boolean).join("\n") }; }), "text/calendar");
      note(T("캘린더 파일을 받았어요. 보내 주면 10분 전 알림과 함께 들어가요.", "Calendar file saved. It brings a reminder 10 minutes before each meeting."));
    },
    event: (v) => { close(); if (v.id === D.ev) return; ask = { n: uid(), do: "event", id: v.id }; push(); },
    edit: () => { ask = { n: uid(), do: "edit" }; push(); },
    door: (v) => { close(); ask = { n: uid(), do: "door", id: v.id }; push(); },
    practice: () => {
      const f = focus(), l = D.slots.filter((x) => x.day === f.day), x = l[Math.min(2, l.length - 1)]; close(); $("q").value = "";
      practice = { now: { date: D.days[x.day].date || "2000-01-01", min: x.start + 2 }, step: 0, keep: [log, left] }; log = []; left = {}; at = toast = null; S = R.copy(REAL); S.parked = S.parked.map((p) => Object.assign({}, p, { end: 0 }));
      S.meetings.forEach((m) => { if (m.k >= x.k) { delete S.statuses[m.id]; delete S.absent[m.id]; } });
    },
    later: () => { const f = focus(), n = D.slots[f.k + 1]; if (n) practice.now = { date: D.days[n.day].date || practice.now.date, min: n.start + 2 }; at = toast = null; close(); },
    stop: () => { [log, left] = practice.keep; practice = at = toast = null; close(); rebuild(); },
    wall: () => {
      wall = !wall; close(); const el = document.documentElement;
      try { if (wall && el.requestFullscreen) el.requestFullscreen().catch(() => {}); else if (!wall && document.fullscreenElement) document.exitFullscreen(); } catch (e) { /* the page fills the window then */ }
    },
  };
  let last = { at: 0, what: "", sheet: "" };
  function twice(b) {                       // the second tap of a double tap: it must not take back the first, nor press what has just come up under the finger
    const t = Date.now(), what = [b.dataset.act, b.dataset.id, b.dataset.v].join(), again = t - last.at < 350 && (last.sheet !== sheetKey || (what === last.what && /^(done|miss|out)/.test(what)));
    if (!again) last = { at: t, what: what, sheet: sheetKey };
    return again;
  }
  document.addEventListener("click", (e) => {
    const c = e.target.closest("[data-cn]");
    if (c) {
      if (c.disabled) return; const x = c.dataset, l = x.e && log.find((q) => q.id === x.e), t = l && l.tell[+x.i], m = x.mid && meet(x.mid);
      if (!t && !m) return;
      BizContact.click(c, draw, t ? tellCtx(t, clock()) : ctx(m));
      if (t && /mail|sms|copy|li|call/.test(x.cn)) setTimeout(() => { t.told = true; keep(); draw(); }, 1400);     // long enough to read what happened
      return;
    }
    const b = e.target.closest("[data-act]"); if (!b || b.disabled || twice(b)) return;
    A[b.dataset.act](b.dataset); draw();
  });
  $("q").addEventListener("input", draw);
  $("q").addEventListener("keydown", (e) => { if (e.key === "Enter") { const b = document.querySelector("#main .quick [data-act], #main .hit"); if (b) { e.target.blur(); b.click(); } } });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") { if (stack.length) stack.pop(); else if (wall) { A.wall(); } else if ($("q").value) { $("q").value = ""; } else return; draw(); }
    if (e.key === "/" && !/INPUT|TEXTAREA/.test((document.activeElement || {}).tagName || "")) { e.preventDefault(); $("q").focus(); }
  });
  // the phone's Back closes what is open instead of leaving the page: one entry in the history stands for "something is open"
  let entry = false;
  const opened = (on) => { if (on && !entry) { entry = true; history.pushState({ sheet: 1 }, ""); } };
  window.addEventListener("popstate", () => {
    entry = false;
    if (stack.length) stack.pop(); else if (wall) A.wall(); else { setTimeout(() => window.parent.history.back()); return; }        // nothing was open: on to the page before (a frame may only move itself)
    draw();
  });
  document.addEventListener("fullscreenchange", () => { if (!document.fullscreenElement && wall) { wall = false; draw(); } });
  // pull the sheet down to close it
  let y0 = null; const sheet = $("sheet");
  sheet.addEventListener("touchstart", (e) => { y0 = $("page").scrollTop <= 0 ? e.touches[0].clientY : null; }, { passive: true });
  sheet.addEventListener("touchmove", (e) => { if (y0 != null) sheet.style.transform = "translateY(" + Math.max(0, e.touches[0].clientY - y0) + "px)"; }, { passive: true });
  sheet.addEventListener("touchend", (e) => { const d = y0 == null ? 0 : e.changedTouches[0].clientY - y0; y0 = null; sheet.style.transform = ""; if (d > 90) { close(); draw(); } });
  window.addEventListener("online", () => { if (D) { push(); draw(); } }); window.addEventListener("offline", () => { if (D) draw(); });
  setInterval(() => { if (!D) return; if (queue.length && Date.now() - queue[0].at > 10000 && navigator.onLine !== false) push(); draw(); }, 5000);
  setInterval(() => {
    let box = null;                          // Streamlit's box about a lost connection would block this screen, which works on without one
    try { box = Array.from(window.parent.document.querySelectorAll('[data-testid="stDialog"]')).find((x) => /^connection error/i.test(x.textContent.trim())); } catch (e) { /* another site's page around it */ }
    if (box) { const b = box.querySelector("button"); if (b) b.click(); lost = true; }
    if (D && (box || (toast && Date.now() > toast.until))) draw();
  }, 700);

  window.addEventListener("message", (e) => {
    const msg = e.data, d = msg && msg.type === "streamlit:render" && msg.args && msg.args.data; if (!d) return;
    lost = false; const first = !D || D.ev !== d.ev, got = R.read(d), known = new Set(d.done || []), no = new Map((d.refused || []).map((x) => [x[0], x])), bad = queue.map((q) => no.get(q.op.id)).filter(Boolean);
    if (first) {                             // the event was opened: what was still on its way when the page closed goes on
      D = got.D; queue = []; log = []; left = {}; practice = at = toast = null; stack = []; $("q").value = "";
      try { const k = JSON.parse(localStorage.getItem(store()) || "{}"); queue = d.ro ? [] : (k.queue || []).filter((q) => Date.now() - q.at < 864e5); log = (k.log || []).filter((x) => Date.now() - x.at < 5 * 864e5 && x.back.op && x.tell.every((t) => t.items)); left = k.left || {}; } catch (x) { /* private window */ }
    }
    const lang = D.lang; D = got.D; REAL = got.st;
    queue = queue.filter((q) => !known.has(q.op.id));
    log = log.filter((x) => !no.has(x.id));
    if (bad.length) note(WHY[bad[0][1]](bad[0][2]));
    if (!practice) { keep(); rebuild(); }
    if (first && queue.length) push();
    document.documentElement.lang = D.lang; if (lang !== D.lang) shown = {};
    if (d.drill && d.drill !== drill) { drill = d.drill; if (!practice) A.practice(); }   // "practice" was pressed on another page
    draw();
  });
  // writing to the two sides of a meeting: the board's window, from the board's folder
  const sc = document.createElement("script");
  sc.src = location.pathname.replace("bizmatch_onsite", "bizmatch_board").replace(/[^/]*$/, "") + "contact.js?v=3";
  sc.onload = draw; document.head.appendChild(sc);
  send("streamlit:componentReady", { apiVersion: 1 });
  send("streamlit:setFrameHeight", { height: 700 });
})();
