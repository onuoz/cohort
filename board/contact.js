// Writing to both sides of one meeting. Used by the matching board.
// Nothing is sent from here: a button opens the person's own mail app or LinkedIn with the text ready.
window.BizContact = (function () {
  "use strict";
  const drafts = {};          // what somebody typed over a message, until the meeting moves
  const langs = {};           // message language picked by hand
  const esc = (s) => String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const pad = (n) => String(n).padStart(2, "0");
  const fmt = (m) => pad(Math.floor(m / 60)) + ":" + pad(Math.floor(m % 60));
  const hangul = (s) => /[\uac00-\ud7a3]/.test(s || "");
  const SIDES = ["startup", "host"];
  let o = null, said = {};    // o = {m, slot, data, dry}; said = the short note under a side after a press

  const T = (ko, en) => (o.data.lang === "ko" ? ko : en);
  const card = (sd) => ((o.data.contacts || {})[sd] || {})[o.m[sd]] || {};
  const key = (sd) => [o.data.ev || "", o.data.day, o.m.id, o.slot.k, o.m.table, sd].join("|");
  function ko(sd) {
    if (langs[key(sd)]) return langs[key(sd)] === "ko";
    const c = card(sd);
    return hangul(c.kr) || hangul(c.contact) || hangul(o.m[sd]);
  }
  function when(k) {
    const t = fmt(o.slot.start) + "-" + fmt(o.slot.end), p = (o.data.date || "").split("-").map(Number);
    if (p.length !== 3) return t;
    const d = new Date(Date.UTC(p[0], p[1] - 1, p[2])), f = (x) => new Intl.DateTimeFormat("en-US", Object.assign({ timeZone: "UTC" }, x)).format(d);
    return k ? p[1] + "월 " + p[2] + "일(" + "일월화수목금토"[d.getUTCDay()] + ") " + t : f({ weekday: "short", month: "short", day: "numeric" }) + ", " + t;
  }
  function subject(sd) {
    const other = o.m[sd === "startup" ? "host" : "startup"], ev = o.data.eventName ? o.data.eventName + ": " : "";
    return ko(sd) ? ev + other + " 미팅 안내" : ev + "your meeting with " + other;
  }
  function text(sd) {
    if (drafts[key(sd)] != null) return drafts[key(sd)];
    const k = ko(sd), c = card(sd), os = sd === "startup" ? "host" : "startup", x = card(os), who = (k && x.kr) || o.m[os];
    const about = os === "startup" ? (k ? x.introKr || x.intro : x.intro) || x.tags : [x.contact, x.title].filter(Boolean).join(", ");
    const ev = o.data.eventName, tn = (o.data.names && o.data.names.table) || "Table", by = o.data.sender ? "\n" + o.data.sender : "";
    const first = (c.contact || "").trim();
    if (k) {
      const nm = c.kr || o.m[sd], tb = /^table$/i.test(tn) ? "테이블" : tn;
      return "안녕하세요, " + nm + (first ? " " + first + "님" : " 담당자님") + ".\n" + (ev ? ev + " " : "") + (/비즈매칭/.test(ev) ? "" : "비즈매칭 ") + "미팅을 안내드립니다.\n\n상대: " + who + (about ? " (" + about + ")" : "")
        + "\n일시: " + when(true) + " (현지 시간)\n자리: " + tb + " " + o.m.table + "\n\n시작 5분 전까지 자리로 와 주세요. 이 시간이 어려우시면 답장 부탁드립니다.\n\n감사합니다." + by;
    }
    const tb = tn === "테이블" ? "Table" : tn;
    return "Hi " + (first && !hangul(first) ? first.split(/\s+/)[0] : "there") + ",\n\nYour 1:1 meeting" + (ev ? " at " + ev : "") + " is set.\n\nWith: " + who + (about ? " (" + about + ")" : "")
      + "\nWhen: " + when(false) + " (local time)\nWhere: " + tb + " " + o.m.table + "\n\nPlease come to the table 5 minutes early. If this time does not work for you, just reply to this message.\n\nBest regards," + by;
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
      + '<textarea data-cntext="' + sd + '" rows="11" aria-label="' + esc(o.m[sd]) + " " + T("에게 보낼 문구", "message") + '">' + esc(text(sd)) + "</textarea>"
      + '<div class="cna">' + acts.join("") + '<button class="cnl" data-cn="lang" data-side="' + sd + '">' + (ko(sd) ? T("영어로", "In English") : T("한국어로", "In Korean")) + "</button></div>"
      + '<p class="cnn" role="status">' + (said[sd] || (!c.email && !li ? T("회사 정보에 이메일이나 LinkedIn을 저장하면 바로 연락할 수 있어요.", "Save an email or LinkedIn under Companies to write to them directly.") : "")) + "</p></section>";
  }
  function open(x) { if (!o || o.m.id !== x.m.id) said = {}; o = x; }
  function html(x) { open(x); return '<div class="cn">' + (o.dry ? '<p class="cnn">' + T("연습 중에는 보낼 수 없어요.", "Sending is off in practice.") + "</p>" : "") + SIDES.map(side).join("") + "</div>"; }

  function go(url, blank) { const a = document.createElement("a"); a.href = url; a.rel = "noopener noreferrer"; if (blank) a.target = "_blank"; document.body.appendChild(a); a.click(); a.remove(); }
  function copy(t) {
    const old = () => { const a = document.createElement("textarea"); a.value = t; a.style.cssText = "position:fixed;top:0;opacity:0"; document.body.appendChild(a); a.select(); let ok = false; try { ok = document.execCommand("copy"); } catch (e) { /* not allowed */ } a.remove(); return ok; };
    return navigator.clipboard && navigator.clipboard.writeText ? navigator.clipboard.writeText(t).then(() => true, old) : Promise.resolve(old());
  }
  // a press on one of the buttons; redraw() puts the panel back on screen
  function click(b, redraw) {
    const sd = b.dataset.side, act = b.dataset.cn, t = text(sd), c = card(sd), was = o;
    const say = (m) => { if (o !== was && o.m.id !== was.m.id) return; said = {}; said[sd] = m; redraw(); };
    if (act === "lang") { langs[key(sd)] = ko(sd) ? "en" : "ko"; delete drafts[key(sd)]; said = {}; redraw(); return; }
    if (act === "copy") { copy(t).then((ok) => say(ok ? T("복사했어요. 메일이나 LinkedIn에 붙여넣으세요.", "Copied. Paste it into your mail or LinkedIn.") : T("복사하지 못했어요. 문구를 길게 눌러 복사해 주세요.", "Could not copy. Select the text and copy it."))); return; }
    if (o.dry) return;
    if (act === "mail") { go("mailto:" + encodeURIComponent(c.email).replace(/%40/g, "@") + "?subject=" + encodeURIComponent(subject(sd)) + "&body=" + encodeURIComponent(t.replace(/\n/g, "\r\n"))); say(T("메일 앱에서 확인하고 보내세요.", "Check it in your mail app, then send.")); }
    if (act === "li") { copy(t).then((ok) => say(ok ? T("문구를 복사했어요. LinkedIn 메시지에 붙여넣으세요.", "Copied. Paste it into the LinkedIn message.") : T("LinkedIn을 열었지만 복사는 못 했어요.", "LinkedIn is open, but the text was not copied."))); go(c.linkedin || find(sd), true); }
  }
  document.addEventListener("input", (e) => { const sd = e.target.dataset && e.target.dataset.cntext; if (sd && o) drafts[key(sd)] = e.target.value; });
  const st = document.createElement("style");
  st.textContent = ".cn{display:grid;gap:18px;text-align:left}.cn .cnh b{display:block;font-size:15px;font-weight:600}.cn .cnh small{display:block;color:var(--mut);font-size:13px;margin-top:1px;overflow-wrap:anywhere}"
    + ".cn textarea{display:block;width:100%;margin:10px 0;padding:12px 14px;border:0;border-radius:12px;background:#F5F5F7;color:var(--ink);font:inherit;font-size:14px;line-height:1.55;resize:vertical;outline:none;field-sizing:content;max-height:380px;word-break:keep-all;overflow-wrap:anywhere}"
    + ".cn textarea:focus{box-shadow:0 0 0 3px rgba(43,101,217,.16)}@media (pointer:coarse){.cn textarea{font-size:16px}}"
    + ".cn .cna{display:flex;flex-wrap:wrap;gap:8px;align-items:center}.cn .cnb,.cn .cnl{border:0;border-radius:99px;min-height:36px;padding:0 16px;font-size:14px;font-weight:500;cursor:pointer;color:var(--ink);background:rgba(118,118,128,.12)}"
    + ".cn .cnb:hover{background:rgba(118,118,128,.2)}.cn .cnb.pri,.cn .cnb.pri:hover{background:var(--cob);color:#fff;font-weight:600}.cn .cnb:disabled{opacity:.4;cursor:default}"
    + ".cn .cnl,.cn .cnl:hover{background:none;color:var(--cob);padding:0 6px}@media (pointer:coarse){.cn .cnb,.cn .cnl{min-height:44px}}"
    + ".cn .cnn{margin:8px 0 0;color:var(--mut);font-size:13px;font-weight:400;line-height:1.5;word-break:keep-all}.cn .cnn:empty{display:none}";
  document.head.appendChild(st);
  return { html: html, click: click, typing: () => !!(document.activeElement && document.activeElement.dataset && document.activeElement.dataset.cntext) };
})();
