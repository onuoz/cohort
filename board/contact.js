// Writing to the two sides of a meeting. Used by the matching board and the on-site screen.
// Nothing is sent from here: a button opens the person's own mail app, messages or LinkedIn with the text ready.
window.BizContact = (function () {
  "use strict";
  const drafts = {};          // what somebody typed over a message, until the meeting moves
  const langs = {};           // message language picked by hand
  const esc = (s) => String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const pad = (n) => String(n).padStart(2, "0");
  const fmt = (m) => pad(Math.floor(m / 60)) + ":" + pad(Math.floor(m % 60));
  const hangul = (s) => /[\uac00-\ud7a3]/.test(s || "");
  const SIDES = ["startup", "host"];
  const wide = {};            // texts opened on the small cards
  // o = {m, slot, data, dry, change, soon}: change = {type: new, swap, moved or cancel, was} when the text is about a change,
  // soon = it is about to start; group = several such changes for one company, told in one text
  // said = the short note under a text after a press
  let o = null, said = {};

  const T = (ko, en) => (o.data.lang === "ko" ? ko : en);
  const card = (sd) => ((o.data.contacts || {})[sd] || {})[o.m[sd]] || {};
  const key = (sd) => [o.data.ev || "", sd].concat((o.group || [o]).map((x) => [o.data.day, x.m.id, x.slot.k, x.m.table, x.change ? x.change.type : ""].join("|"))).join("|");
  function ko(sd) {
    if (langs[key(sd)]) return langs[key(sd)] === "ko";
    const c = card(sd);
    return hangul(c.kr) || hangul(c.contact) || hangul(o.m[sd]);
  }
  function when(k, slot) {
    const z = slot || o.slot, t = fmt(z.start) + "-" + fmt(z.end), p = (z.date || o.data.date || "").split("-").map(Number);
    if (p.length !== 3) return t;
    const d = new Date(Date.UTC(p[0], p[1] - 1, p[2])), f = (x) => new Intl.DateTimeFormat("en-US", Object.assign({ timeZone: "UTC" }, x)).format(d);
    return k ? p[1] + "월 " + p[2] + "일(" + "일월화수목금토"[d.getUTCDay()] + ") " + t : f({ weekday: "short", month: "short", day: "numeric" }) + ", " + t;
  }
  const evName = (k) => { const e = o.data.eventName || ""; return k ? e : e.replace(/[\uac00-\ud7a3]+/g, " ").replace(/\s+/g, " ").trim(); };   // in an English text without its Korean words
  const called = (sd, k, name) => (k && (((o.data.contacts || {})[sd] || {})[name || o.m[sd]] || {}).kr) || name || o.m[sd];
  function subject(sd) {
    const k = ko(sd), other = o.m[sd === "startup" ? "host" : "startup"], ev = evName(k) ? evName(k) + ": " : "", ch = o.change && o.change.type;
    if (o.group) return ev + (k ? "미팅 일정이 " + o.group.length + "건 바뀌었습니다" : o.group.length + " changes in your 1:1 meetings");
    if (k) return ev + other + { new: " 미팅이 잡혔습니다", swap: " 미팅으로 바뀌었습니다", moved: " 미팅 시간이 바뀌었습니다", cancel: " 미팅이 취소되었습니다" }[ch] || ev + other + " 미팅 안내";
    return ev + ({ new: "a new meeting with ", swap: "your meeting is now with ", moved: "new time for your meeting with ", cancel: "your meeting is cancelled: " }[ch] || "your meeting with ") + other;
  }
  function text(sd) {
    if (drafts[key(sd)] != null) return drafts[key(sd)];
    const k = ko(sd), c = card(sd), os = sd === "startup" ? "host" : "startup", x = card(os), who = called(os, k), ch = o.change || {}, was = ch.was || {};
    const about = ch.type === "cancel" ? "" : os === "startup" ? (k ? x.introKr || x.intro : x.intro) || x.tags : [x.contact, x.title].filter(Boolean).join(", ");
    const ev = evName(k), tn = (o.data.names && o.data.names.table) || "Table", by = o.data.sender ? "\n" + o.data.sender : "";
    const first = (c.contact || "").trim();
    if (o.group) return many(sd, os, k, tn, first, by);
    if (k) {
      const nm = called(sd, k), tb = /^table$/i.test(tn) ? "테이블" : tn, what = (ev ? ev + " " : "") + (/비즈매칭/.test(ev) ? "" : "비즈매칭 ") + "미팅";
      const lead = { new: what + "이 새로 잡혀 안내드립니다.", swap: what + " 상대가 바뀌어 안내드립니다. 시간과 자리는 그대로입니다.", moved: what + " 시간이 바뀌어 안내드립니다.",
        cancel: what + "이 아래와 같이 취소되어 안내드립니다." }[ch.type] || what + "을 안내드립니다.";
      const end = ch.type === "cancel" ? "갑작스럽게 바뀌어 죄송합니다. 새 미팅이 잡히면 바로 안내드리겠습니다."
        : (o.soon ? "곧 시작하니 지금 바로 자리로 와 주세요." : "시작 5분 전까지 자리로 와 주세요.") + " 이 시간이 어려우시면 답장 부탁드립니다.";
      return "안녕하세요, " + nm + (first ? " " + first + "님" : " 담당자님") + ".\n" + lead + "\n\n상대: " + who + (about ? " (" + about + ")" : "") + (was.other ? "\n바뀌기 전: " + called(os, k, was.other) : "")
        + "\n일시: " + when(true) + " (현지 시간)" + (was.slot ? "\n바뀌기 전: " + when(true, was.slot) : "") + (ch.type === "cancel" ? "" : "\n자리: " + tb + " " + o.m.table) + "\n\n" + end + "\n\n감사합니다." + by;
    }
    const tb = tn === "테이블" ? "Table" : tn, at = ev ? " at " + ev : "";
    const lead = { new: "You have a new 1:1 meeting" + at + ".", swap: "There is a change in your 1:1 meetings" + at + ": you are now meeting another company. Time and table stay the same.",
      moved: "Your 1:1 meeting" + at + " has moved to a new time.", cancel: "Unfortunately the 1:1 meeting below" + at + " is cancelled." }[ch.type] || "Your 1:1 meeting" + at + " is set.";
    const end = ch.type === "cancel" ? "Sorry for the short notice. We will write again as soon as we have found you another meeting."
      : (o.soon ? "It is about to start, so please come to the table right away." : "Please come to the table 5 minutes early.") + " If this time does not work for you, just reply to this message.";
    return "Hi " + (first && !hangul(first) ? first.split(/\s+/)[0] : "there") + ",\n\n" + lead + "\n\nWith: " + who + (about ? " (" + about + ")" : "") + (was.other ? "\nBefore: " + was.other : "")
      + "\nWhen: " + when(false) + " (local time)" + (was.slot ? "\nBefore: " + when(false, was.slot) : "") + (ch.type === "cancel" ? "" : "\nWhere: " + tb + " " + o.m.table) + "\n\n" + end + "\n\nBest regards," + by;
  }
  function many(sd, os, k, tn, first, by) {
    const ev = evName(k), l = o.group, off = l.every((x) => x.change.type === "cancel"), soon = l.find((x) => x.soon), tb = k ? (/^table$/i.test(tn) ? "테이블" : tn) : tn === "테이블" ? "Table" : tn;
    const W = k ? { new: "새 미팅", swap: "상대 바뀜", moved: "시간 바뀜", cancel: "취소" } : { new: "New meeting", swap: "Now meeting", moved: "New time", cancel: "Cancelled" }, before = k ? " (바뀌기 전: " : " (before: ";
    const line = (x) => { const w = x.change.was || {}; return "[" + W[x.change.type] + "] " + called(os, k, x.m[os]) + (w.other ? before + called(os, k, w.other) + ")" : "") + "\n" + when(k, x.slot) + (x.change.type === "cancel" ? "" : ", " + tb + " " + x.m.table) + (w.slot ? before + when(k, w.slot) + ")" : ""); };
    if (k) return "안녕하세요, " + called(sd, k) + (first ? " " + first + "님" : " 담당자님") + ".\n" + (ev ? ev + " " : "") + (/비즈매칭/.test(ev) ? "" : "비즈매칭 ") + "미팅 " + l.length + "건이 " + (off ? "취소되어" : "바뀌어") + " 안내드립니다. 모두 현지 시간입니다.\n\n"
      + l.map(line).join("\n\n") + "\n\n" + (off ? "갑작스럽게 바뀌어 죄송합니다. 새 미팅이 잡히면 바로 안내드리겠습니다." : (soon ? fmt(soon.slot.start) + " 미팅은 곧 시작하니 지금 바로 자리로 와 주세요. " : "") + "어려운 시간이 있으시면 답장 부탁드립니다.") + "\n\n감사합니다." + by;
    return "Hi " + (first && !hangul(first) ? first.split(/\s+/)[0] : "there") + ",\n\n" + (off ? "Unfortunately " + l.length + " of your 1:1 meetings" + (ev ? " at " + ev : "") + " are cancelled." : l.length + " of your 1:1 meetings" + (ev ? " at " + ev : "") + " have changed.") + " All times are local.\n\n"
      + l.map(line).join("\n\n") + "\n\n" + (off ? "Sorry for the short notice. We will write again as soon as we have found you another meeting." : (soon ? "The " + fmt(soon.slot.start) + " meeting is about to start, so please come to the table right away. " : "") + "If a time does not work for you, just reply to this message.") + "\n\nBest regards," + by;
  }
  // no profile saved: look the person up by name and company
  const find = (sd) => "https://www.linkedin.com/search/results/people/?keywords=" + encodeURIComponent([card(sd).contact, o.m[sd]].filter(Boolean).join(" "));
  function side(sd) {
    const c = card(sd), li = /^https:\/\//i.test(c.linkedin || ""), b = (act, label, pri) => '<button class="cnb' + (pri ? " pri" : "") + '" data-cn="' + act + '" data-side="' + sd + '"' + (o.dry && act !== "copy" ? " disabled" : "") + ">" + label + "</button>";
    const reach = [c.contact, c.email, c.phone].filter(Boolean).map(esc).join(", "), acts = [];
    if (c.email) acts.push(b("mail", T("이메일 쓰기", "Email"), true));
    acts.push(b("li", li ? T("LinkedIn 열기", "Open LinkedIn") : T("LinkedIn에서 찾기", "Find on LinkedIn"), !acts.length));
    acts.push(b("copy", T("문구 복사", "Copy")));
    return '<section class="cns"><div class="cnh"><b>' + esc(o.m[sd]) + "</b><small>" + (reach || T("저장된 연락처가 없어요", "No contact details saved")) + "</small></div>"
      + '<textarea data-cntext="' + sd + '" data-cnkey="' + esc(key(sd)) + '" rows="11" aria-label="' + esc(o.m[sd]) + " " + T("에게 보낼 문구", "message") + '">' + esc(text(sd)) + "</textarea>"
      + '<div class="cna">' + acts.join("") + '<button class="cnl" data-cn="lang" data-side="' + sd + '">' + (ko(sd) ? T("영어로", "In English") : T("한국어로", "In Korean")) + "</button></div>"
      + '<p class="cnn" role="status">' + (said[key(sd)] || (!c.email && !li ? T("회사 정보에 이메일이나 LinkedIn을 저장하면 바로 연락할 수 있어요.", "Save an email or LinkedIn under Companies to write to them directly.") : "")) + "</p></section>";
  }
  function open(x) { o = x; }
  function html(x) { open(x); return '<div class="cn">' + (o.dry ? '<p class="cnn">' + T("연습 중에는 보낼 수 없어요.", "Sending is off in practice.") + "</p>" : "") + SIDES.map(side).join("") + "</div>"; }

  // the same for one side in a small space: only what works for this person, and the text behind a button. d: more data- attributes
  const touch = () => !!(window.matchMedia && matchMedia("(pointer:coarse)").matches);
  const dial = (p) => { const n = String(p || "").replace(/[^\d+]/g, ""); return /^01\d/.test(n) ? "+82" + n.slice(1) : n; };   // a Korean mobile, called from abroad
  function ways(x, sd) {
    open(x); const c = card(sd), n = dial(c.phone), out = [];
    if (n.length > 6 && touch()) out.push(["call", T("전화", "Call")], ["sms", T("문자", "Text")]);
    if (c.email) out.push(["mail", T("메일", "Email")]);
    if (!out.length) out.push(["li", c.linkedin ? "LinkedIn" : T("LinkedIn에서 찾기", "Find on LinkedIn")]);
    return out;
  }
  function small(x, sd, d) {
    open(x); const k = key(sd), more = Object.keys(d || {}).map((a) => " data-" + a + '="' + esc(d[a]) + '"').join("");
    const b = (act, label, cls) => '<button class="' + (cls || "b") + '" data-cn="' + act + '" data-side="' + sd + '"' + more + (o.dry && !/copy|show|lang/.test(act) ? " disabled" : "") + ">" + label + "</button>";
    return '<div class="pills">' + ways(x, sd).map((w) => b(w[0], w[1])).join("") + b("copy", T("문구 복사", "Copy text")) + b("show", wide[k] ? T("접기", "Fold") : T("문구 보기", "Show text"), "link") + "</div>"
      + (wide[k] ? '<div class="cn"><textarea data-cntext="' + sd + '" data-cnkey="' + esc(k) + '" rows="9" aria-label="' + esc(o.m[sd]) + '">' + esc(text(sd)) + "</textarea>" + b("lang", ko(sd) ? T("영어로", "In English") : T("한국어로", "In Korean"), "link") + "</div>" : "")
      + (said[k] ? '<p class="cnn" role="status">' + said[k] + "</p>" : "");
  }

  function go(url, blank) { const a = document.createElement("a"); a.href = url; a.rel = "noopener noreferrer"; if (blank) a.target = "_blank"; document.body.appendChild(a); a.click(); a.remove(); }
  function copy(t) {
    const old = () => { const a = document.createElement("textarea"); a.value = t; a.style.cssText = "position:fixed;top:0;opacity:0"; document.body.appendChild(a); a.select(); let ok = false; try { ok = document.execCommand("copy"); } catch (e) { /* not allowed */ } a.remove(); return ok; };
    return navigator.clipboard && navigator.clipboard.writeText ? navigator.clipboard.writeText(t).then(() => true, old) : Promise.resolve(old());
  }
  // a press on one of the buttons; redraw() puts the panel back on screen
  function click(b, redraw, x) {
    if (x) open(x);
    const sd = b.dataset.side, act = b.dataset.cn, t = text(sd), c = card(sd), k = key(sd);
    const say = (m) => { said = {}; said[k] = m; redraw(); };
    if (act === "show") { wide[k] = !wide[k]; redraw(); return; }
    if (act === "lang") { langs[k] = ko(sd) ? "en" : "ko"; delete drafts[k]; said = {}; redraw(); return; }
    if (act === "copy") { copy(t).then((ok) => say(ok ? T("복사했어요. 메일이나 메시지에 붙여넣으세요.", "Copied. Paste it into your mail or a message.") : T("복사하지 못했어요. 문구를 길게 눌러 복사해 주세요.", "Could not copy. Select the text and copy it."))); return; }
    if (o.dry) return;
    if (act === "call") { go("tel:" + dial(c.phone)); return; }
    if (act === "sms") { go("sms:" + dial(c.phone) + "?&body=" + encodeURIComponent(t)); say(T("문자 앱에서 확인하고 보내세요.", "Check it in your messages, then send.")); }
    if (act === "mail") { go("mailto:" + encodeURIComponent(c.email).replace(/%40/g, "@") + "?subject=" + encodeURIComponent(subject(sd)) + "&body=" + encodeURIComponent(t.replace(/\n/g, "\r\n"))); say(T("메일 앱에서 확인하고 보내세요.", "Check it in your mail app, then send.")); }
    if (act === "li") { copy(t).then((ok) => say(ok ? T("문구를 복사했어요. LinkedIn 메시지에 붙여넣으세요.", "Copied. Paste it into the LinkedIn message.") : T("LinkedIn을 열었지만 복사는 못 했어요.", "LinkedIn is open, but the text was not copied."))); go(c.linkedin || find(sd), true); }
  }
  document.addEventListener("input", (e) => { const k = e.target.dataset && e.target.dataset.cnkey; if (k) drafts[k] = e.target.value; });
  const st = document.createElement("style");
  st.textContent = ".cn{display:grid;gap:18px;text-align:left}.cn .cnh b{display:block;font-size:15px;font-weight:600}.cn .cnh small{display:block;color:var(--mut);font-size:13px;margin-top:1px;overflow-wrap:anywhere}"
    + ".cn textarea{display:block;width:100%;margin:10px 0;padding:12px 14px;border:0;border-radius:12px;background:#F5F5F7;color:var(--ink);font:inherit;font-size:14px;line-height:1.55;resize:vertical;outline:none;field-sizing:content;max-height:380px;word-break:keep-all;overflow-wrap:anywhere}"
    + ".pills+.cn{gap:2px}.pills+.cn textarea{background:#fff}.cn textarea:focus{box-shadow:0 0 0 3px rgba(43,101,217,.16)}@media (pointer:coarse){.cn textarea{font-size:16px}}"
    + ".cn .cna{display:flex;flex-wrap:wrap;gap:8px;align-items:center}.cn .cnb,.cn .cnl{border:0;border-radius:99px;min-height:36px;padding:0 16px;font-size:14px;font-weight:500;cursor:pointer;color:var(--ink);background:rgba(118,118,128,.12)}"
    + ".cn .cnb:hover{background:rgba(118,118,128,.2)}.cn .cnb.pri,.cn .cnb.pri:hover{background:var(--cob);color:#fff;font-weight:600}.cn .cnb:disabled{opacity:.4;cursor:default}"
    + ".cn .cnl,.cn .cnl:hover{background:none;color:var(--cob);padding:0 6px}@media (pointer:coarse){.cn .cnb,.cn .cnl{min-height:44px}}"
    + ".cnn{margin:8px 0 0;color:var(--mut);font-size:13px;font-weight:400;line-height:1.5;word-break:keep-all}.cnn:empty{display:none}";
  document.head.appendChild(st);
  return { html: html, small: small, click: click, typing: () => !!(document.activeElement && document.activeElement.dataset && document.activeElement.dataset.cntext) };
})();
