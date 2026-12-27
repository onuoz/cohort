"""Side events of a program (networking party, dinner, demo night): details, budget, run of show, guests and
check-in, to-dos, and the invitation text.

A program keeps them under `sides`: {id: event}. Costs, the run of show, to-dos and guests are {id: row} too, not
lists, so two people changing different rows at the same moment (checking guests in at the door) both keep
their change (programs.merge3 merges dicts key by key).

Text such as a chat message or an email can be pasted: `read_text` finds the date, time, head count, budget,
sponsor, venue and audience in it (no AI). programs.py draws this as a tab.
"""
from __future__ import annotations

import copy
import io
import re
from datetime import date, timedelta

import streamlit as st

import docgen
import ui
from i18n import lang

STR = {
    "cap": ("Networking parties, dinners and demo nights around the program: money, timing, guests and to-dos.",
            "프로그램과 함께 여는 네트워킹 파티, 디너, 데모 나이트를 관리해요. 예산, 진행표, 게스트, 할 일까지 여기서 끝나요."),
    "paste": ("Paste what you have", "받은 내용 붙여넣기"),
    "paste_cap": ("A chat message or an email is fine. The date, time, head count, budget, sponsor and place are "
                  "picked out for you.", "카톡이나 이메일 그대로 괜찮아요. 날짜, 시간, 인원, 예산, 스폰서, 장소를 알아서 골라 채워요."),
    "paste_ph": ("Networking party\nVenue: Marco Polo 706\nJan 8, 5:30 - 6:30 PM, 100 guests, budget $25k\nMain sponsor: ABC, Jane Kim",
                 "네트워킹 파티\n장소: Marco Polo 706\n1월 8일 5시30 - 6시30, 예상 인원 100명, 예산 25k USD\n메인 스폰서: ABC, 홍길동"),
    "read_new": ("Create from this", "이 내용으로 만들기"), "read_fill": ("Fill in", "채우기"),
    "blank": ("Start empty", "빈 행사로 시작"), "add": ("Add an event", "행사 추가"),
    "nothing": ("Nothing was recognised. Try adding a date, a time or a head count.",
                "알아볼 수 있는 내용이 없었어요. 날짜, 시간, 인원 중 하나라도 넣어 주세요."),
    "filled": ("Filled in: {x}", "채웠어요: {x}"),
    "pm": ("The time had no AM or PM, so it was read as the evening.", "오전·오후 표시가 없어서 오후로 봤어요."),
    "new_name": ("New event", "새 행사"), "party": ("Networking party", "네트워킹 파티"),
    "s_info": ("Details", "기본 정보"), "s_budget": ("Budget", "예산"), "s_run": ("Run of show", "진행표"),
    "s_guests": ("Guests", "게스트"), "s_todo": ("To-dos", "할 일"), "s_invite": ("Invitation", "초대장"),
    "f_name": ("Event name", "행사 이름"), "f_date": ("Date", "날짜"), "f_start": ("Starts", "시작"), "f_end": ("Ends", "끝"),
    "f_venue": ("Venue", "장소"), "f_guests": ("Expected guests", "예상 인원"), "f_budget": ("Total budget", "총예산"),
    "f_cur": ("Currency", "통화"), "f_sponsor": ("Main sponsor", "메인 스폰서"),
    "f_contact": ("Sponsor contact", "스폰서 담당자"), "f_audience": ("Who is invited", "초대 대상"),
    "f_host": ("Hosted by", "주최"), "f_rsvp": ("RSVP by", "RSVP 마감"), "f_note": ("Notes", "메모"),
    "h_time": ("17:30, 5:30pm or 5시30 all work", "17:30, 5:30pm, 5시30 다 돼요"),
    "h_money": ("25000, 25k or 3천만 all work", "25000, 25k, 3천만 다 돼요"),
    "bad": ("Could not read: {x}", "읽지 못했어요: {x}"),
    "m_when": ("Until the event", "행사까지"), "m_rsvp": ("Coming", "참석 확정"), "m_came": ("Checked in", "체크인"),
    "m_left": ("Budget left", "남은 예산"), "m_over": ("Over budget", "예산 초과"), "m_todo": ("To-dos done", "끝난 할 일"),
    "today": ("Today", "오늘"), "days": ("{n} days", "{n}일"), "past": ("Finished", "종료"),
    "b_fill": ("Start with the usual items", "기본 항목으로 시작"),
    "b_fill_cap": ("A first split of the budget to correct once quotes arrive.", "예산을 임시로 나눠 넣어요. 견적이 오면 고치면 돼요."),
    "c_item": ("Item", "항목"), "c_est": ("Planned", "예상 금액"), "c_act": ("Actual", "실제 금액"), "c_status": ("Status", "상태"),
    "c_note": ("Note", "메모"), "c_vendor": ("Vendor", "업체"),
    "b_plan": ("Planned", "예상 합계"), "b_act": ("Actual so far", "실제 합계"), "b_spons": ("Paid by the sponsor", "스폰서 부담금"),
    "b_ours": ("Our share", "우리 부담"),
    "b_help": ("Where an actual amount is typed it replaces the planned one in the money left.",
               "실제 금액을 적으면 남은 예산은 예상 대신 실제 금액으로 계산해요."),
    "r_fill_cap": ("Times are spread between the start and the end.", "시작과 끝 시간에 맞춰 나눠 넣어요."),
    "r_need": ("Type the start and end time under Details first.", "기본 정보에 시작과 끝 시간을 먼저 적어주세요."),
    "c_time": ("Time", "시간"), "c_what": ("What", "내용"), "c_who": ("Who", "담당"),
    "g_list": ("List", "명단"), "g_door": ("Check-in", "현장 체크인"),
    "g_paste": ("Paste a list", "명단 붙여넣기"),
    "g_help": ("Copy the rows in your sheet and paste them here. With a header row any order works; without one it is "
               "name, organisation, type, email. People already on the list are skipped.",
               "시트에서 행을 복사해 붙여넣으세요. 제목 줄이 있으면 순서는 상관없고, 없으면 이름, 소속, 구분, 이메일 순서로 읽어요. "
               "이미 있는 사람은 건너뛰어요."),
    "g_ph": ("Jane Kim\tABC Ventures\tInvestor\tjane@example.com", "홍길동\tABC벤처스\t투자자\thong@example.com"),
    "g_go": ("Add to the list", "명단에 넣기"), "g_none": ("No new names were found.", "새로 넣을 사람이 없었어요."),
    "g_dir": ("Add partners from Companies ({n})", "회사 정보의 파트너 {n}곳 넣기"),
    "g_added": ("{n} added.", "명단에 {n}건을 넣었어요."),
    "c_name": ("Name", "이름"), "c_org": ("Organisation", "소속"), "c_type": ("Type", "구분"), "c_email": ("Email", "이메일"),
    "c_rsvp": ("RSVP", "참석 여부"), "c_came": ("Here", "체크인"),
    "d_find": ("Find a guest", "게스트 찾기"), "d_find_ph": ("Name or organisation", "이름이나 소속"),
    "d_count": ("{n} of {m} checked in", "{m}명 중 {n}명 체크인"), "d_in": ("Check in", "체크인"), "d_undo": ("Undo", "취소"), "d_none": ("Nobody by that name.", "그런 이름이 없어요."),
    "d_walk": ("Add “{x}” and check in", "“{x}” 추가하고 체크인"), "d_empty": ("The guest list is empty.", "아직 명단이 없어요."),
    "d_more": ("{n} more. Search to find them.", "{n}명 더 있어요. 검색해서 찾아보세요."),
    "t_done": ("Done", "완료"), "t_text": ("To-do", "할 일"), "t_due": ("Due", "마감"), "t_owner": ("Owner", "담당"),
    "t_fill_cap": ("Due dates count back from the event day.", "마감일은 행사일에서 거꾸로 계산해요."),
    "i_cap": ("Written from the details, so it follows when they change. Copy it with the button in its corner.",
              "기본 정보로 만든 글이라 정보를 고치면 같이 바뀌어요. 오른쪽 위 버튼으로 복사하세요."),
    "i_name_en": ("Event name in English", "행사 이름 (영문)"), "i_aud_en": ("Who is invited, in English", "초대 대상 (영문)"),
    "i_aud_ph": ("investors and corporate partners", "investors and corporate partners"),
    "x_dl": ("Excel", "엑셀로 받기"), "manage": ("Manage", "관리"),
    "del_ok": ("Delete this event and its lists", "이 행사와 명단을 모두 지울게요"), "del": ("Delete event", "행사 지우기"),
    "deleted": ("Event deleted.", "행사를 지웠어요."),
}
COST = {"": ("", ""), "ask": ("Quote asked", "견적 요청"), "ok": ("Confirmed", "확정"), "paid": ("Paid", "지급 완료")}
RSVP = {"asked": ("Invited", "초대함"), "yes": ("Coming", "참석"), "no": ("Not coming", "불참")}
FIELDS = {"name": "f_name", "date": "f_date", "start": "f_start", "end": "f_end", "venue": "f_venue",
          "guests": "f_guests", "budget": "f_budget", "sponsor": "f_sponsor", "contact": "f_contact",
          "audience": "f_audience"}
SECTIONS = ("s_info", "s_budget", "s_run", "s_guests", "s_todo", "s_invite")


def ss():
    return st.session_state


def T(key: str, **kw) -> str:
    s = STR[key][1 if lang() == "ko" else 0]
    return s.format(**kw) if kw else s


def P():
    import programs   # programs.py draws this module, so it is looked up when needed
    return programs


# ---------------------------------------------------------------- reading what people type
_UNIT = {"억": 1e8, "천만": 1e7, "백만": 1e6, "만": 1e4, "천": 1e3, "k": 1e3, "m": 1e6}
_AMT = r"\d[\d,]*(?:\.\d+)?\s*(?:억|천만|백만|만|천|k(?![a-z])|m(?![a-z]))?"
_CUR = {"USD": r"us\s*\$|us\s*dollars?|usd|달러|불|dollars?|\$", "SGD": r"s\$|sgd|싱가포르\s*달러|싱달러", "KRW": r"₩|krw|won|(?<!인)원"}


def amount(v) -> float | None:
    """25000, '25k', '$25,000', '3천만', '2만5천' -> a number."""
    if isinstance(v, (int, float)) and v == v:
        return float(v)
    parts = re.findall(r"(\d[\d,]*(?:\.\d+)?)\s*(억|천만|백만|만|천|k(?![a-z])|m(?![a-z]))?", str(v or "").lower())
    if not parts:
        return None
    total = 0.0
    for i, (n, u) in enumerate(parts):
        if i and not parts[i - 1][1]:   # a second plain number is something else
            break
        total += float(n.replace(",", "")) * _UNIT.get(u, 1)
    return total


def currency_in(t: str) -> str:
    t = t.lower()
    for c in ("SGD", "USD", "KRW"):
        if re.search(_CUR[c], t):
            return c
    return ""


_TIME = (r"(?P<a{n}>오전|오후|저녁|am|pm)?\s*(?P<h{n}>\d{{1,2}})\s*(?:(?P<c{n}>:|시)\s*(?P<m{n}>\d{{1,2}}|반)?\s*분?)?"
         r"\s*(?P<b{n}>a\.?m\.?|p\.?m\.?)?")


def _hm(a: str, h: str, m: str, b: str) -> tuple[int, bool] | None:
    hour, mins = int(h), 30 if m == "반" else int(m or 0)
    if hour > 24 or mins > 59:
        return None
    tag = (a or b or "").replace(".", "").lower()
    if tag in ("오후", "저녁", "pm") and hour < 12:
        hour += 12
    if tag in ("오전", "am") and hour == 12:
        hour = 0
    return hour * 60 + mins, bool(tag)


def clock(v) -> int | None:
    """'17:30', '5:30pm', '오후 5시 반', '1730' -> minutes after midnight. No AM or PM and before 8: evening."""
    t = str(v or "").strip().lower()
    m4 = re.fullmatch(r"([01]\d|2[0-3])([0-5]\d)", t)
    if m4:
        return int(m4[1]) * 60 + int(m4[2])
    m = re.fullmatch(_TIME.format(n=1), t)
    if not m:
        return None
    r = _hm(m["a1"], m["h1"], m["m1"], m["b1"])
    if r is None:
        return None
    mins, said = r
    return mins + 720 if not said and mins < 480 and not re.match(r"0\d", t) else mins


def hhmm(mins: int | None) -> str:
    return "" if mins is None else f"{mins // 60 % 24:02d}:{mins % 60:02d}"


def ampm(mins: int | None) -> str:
    if mins is None:
        return ""
    h = mins // 60 % 24
    return f"{h % 12 or 12}:{mins % 60:02d} {'AM' if h < 12 else 'PM'}"


_MON = {m: i + 1 for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split())}
_MONS = "|".join(_MON)


def _find_date(t: str, near: tuple) -> tuple[date | None, str]:
    """The first date in the text and the text without it. A date with no year is the one inside the program's
    dates, or the next one to come."""
    pats = ((r"(20\d\d)\s*[-./년]\s*(\d{1,2})\s*[-./월]\s*(\d{1,2})\s*일?\.?", (1, 2, 3)),
            (r"(\d{1,2})\s*월\s*(\d{1,2})\s*일?", (0, 1, 2)),
            (rf"\b({_MONS})[a-z]*\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?\b(?:,?\s*(20\d\d))?", (3, 1, 2)),
            (rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+({_MONS})[a-z]*\.?(?:,?\s*(20\d\d))?", (3, 2, 1)),
            (r"(?<![\d/:])(\d{1,2})/(\d{1,2})(?![\d/])", (0, 1, 2)))
    for pat, (yi, mi, di) in pats:
        m = re.search(pat, t, re.I)
        if not m:
            continue
        mon = _MON.get(m[mi][:3].lower()) or int(m[mi]) if m[mi].isdigit() or m[mi][:3].lower() in _MON else None
        try:
            if yi and m[yi]:
                d = date(int(m[yi]), mon, int(m[di]))
            else:
                a, b, now = near
                lo, hi = (a or now) - timedelta(days=30), (b or a or now) + timedelta(days=45)
                opts = [date(y, mon, int(m[di])) for y in range(lo.year, max(hi.year, now.year + 1) + 1)]
                d = next((x for x in opts if lo <= x <= hi and x >= now), None) or \
                    next((x for x in opts if x >= now), opts[-1])
        except (TypeError, ValueError):
            continue
        return d, t[:m.start()] + " " + t[m.end():]
    return None, t


def _find_time(t: str) -> tuple[int, int | None, bool, str] | None:
    """(start, end, guessed evening, the text without it)."""
    rng = _TIME.format(n=1) + r"\s*(?:-|~|–|—|〜|to|until|부터|에서)\s*" + _TIME.format(n=2)
    for m in re.finditer(rng, t, re.I):
        if not (m["c1"] or m["c2"] or m["a1"] or m["b1"] or m["a2"] or m["b2"]):
            continue   # '10-20' alone is not a time
        a, b = _hm(m["a1"], m["h1"], m["m1"], m["b1"]), _hm(m["a2"], m["h2"], m["m2"], m["b2"])
        if not a or not b:
            continue
        (s, sa), (e, ea) = a, b
        guess = False
        if not sa and ea:                       # 5:30 - 6:30 PM: the first follows the second when that fits
            if s < 720 and s + 720 < e:
                s += 720
        elif not sa and not ea and s < 480 and not re.match(r"\s*0\d", m[0]):
            s, e, guess = s + 720, e + 720 if e < 720 else e, True
        if e <= s and e < 720:
            e += 720
        return s, e, guess, t[:m.start()] + " " + t[m.end():]
    for m in re.finditer(_TIME.format(n=1), t, re.I):
        if not ((m["c1"] and (m["m1"] or m["c1"] == "시")) or m["a1"] or m["b1"]):
            continue
        r = _hm(m["a1"], m["h1"], m["m1"], m["b1"])
        if r:
            s, said = r
            guess = not said and s < 480
            return s + 720 if guess else s, None, guess, t[:m.start()] + " " + t[m.end():]
    return None


_SEP = r"\s*(?:->|→|=>|[:：=\-]|(?:은|는|이|가)(?=\s)|\bis\b)?\s*"
_FILL = r"^(?:(?:이미|일단)?\s*(?:정해졌어요?|정했어요?|정해짐|확정(?:됐어요?|됨)?|confirmed)[\s.,:]*)+"
_ABBR = r"(?<!\bSt)(?<!\bMr)(?<!\bMs)(?<!\bMrs)(?<!\bDr)(?<!\bNo)(?<!\.m)(?<!\.M)"
# where one sentence, or one joined clause, of a paragraph ends
_BREAK = rf"\n|(?<=[가-힣)])[.!?]+\s+|{_ABBR}(?<=[\w)])[.!?]+\s+(?=[A-Z가-힣])|이(?:고요?|구요|며)\b,?\s*"
# a comma after which something else is told: a number, a date, another subject
_NEXT = (r"\s*[,.;]\s*(?=~?\d|약\s|총\s|예상|예산|인원|참석|초대|장소|일시|날짜|시간|담당|(?:메인\s*)?스폰서|후원|(?:around|about|some|we|with|and|venue|"
         rf"budget|contact|guests|main|sponsor)\b|(?:{_MONS})[a-z]*\.?\s+\d)")
_TALK = r"(?:입니다|이에요|예요|이예요|으로\s*(?:해요|합니다)|로\s*(?:해요|합니다)|\s*(?:이미|일단)?\s*확정(?:됨|됐어요)?)$"
_UNSET = r"^(?:미정|미확정|추후|TBD|TBC|to be (?:decided|confirmed))\b[\s,.]*"
_PLACE = r"\d|호텔|홀|룸|타워|스위트|센터|레스토랑|식당|볼룸|라운지|클럽|빌딩|컨벤션|카지노|루프탑|카페"
_KIND = r"만찬|디너|조찬|오찬|브런치|파티|리셉션|데모\s*데이|데모\s*나이트|밋업|해피\s*아워"
_KIND_EN = r"dinner|breakfast|lunch|brunch|party|reception|demo\s+(?:day|night)|meet-?up|happy\s+hour"


def _labelled(line: str, words: str, stop: str = "") -> tuple[str, str] | None:
    """(what the line says after one of the words, the rest of the line). The value ends where the line goes on
    to something else."""
    m = re.search(rf"(?:{words}){_SEP}(.*)$", line, re.I)
    if not m:
        return None
    v = re.sub(_FILL, "", m[1].strip(), flags=re.I)
    cut = re.search(_NEXT + (f"|{stop}" if stop else ""), v, re.I)
    v, after = (v[:cut.start()], v[cut.end():]) if cut else (v, "")
    none = re.match(_UNSET, v, re.I)
    v, after = ("", v[none.end():] + " " + after) if none else (v, after)
    return re.sub(_TALK, "", re.sub(r"^the\s+(?=[A-Z])", "", v.strip(" .,:->→"))).strip(), (line[:m.start()] + " , " + after).strip(" ,")


def _sponsor(v: str) -> tuple[str, str]:
    """'ABC, Jane Kim' -> the company and the person. In 'ABC가 2만 달러를 지원하는 파티' only ABC is the name:
    the rest is handed back."""
    m = re.match(r"(.{2,40}?)(?:이|가|에서|께서)\s+(?=.*(?:지원|후원|협찬|부담|제공|맡))", v)
    if m:
        return m[1], v[m.end():]
    m = re.match(r"([^(]+)\((?:담당자?|contact)\s*[:：]?\s*([^)]+)\)", v, re.I)
    if m:
        return m[1].strip(), m[2].strip()
    name, _, more = (x.strip() for x in re.split(r"([,/])", v + ",", maxsplit=1))
    return name, more.strip(" ,")


def read_text(text: str, near: tuple) -> dict:
    """What a pasted message says about an event, line by line or as one paragraph. `near` is (program start,
    program end, today)."""
    out: dict = {}
    raw = str(text or "").replace("\r", "")
    rest_lines = []
    for ln in (x.strip() for x in re.split(_BREAK, raw)):
        for f, words, stop in (
                ("sponsor", r"(?:(?:main|title|메인|대표)\s*)?(?:sponsor(?:ed\s+by|s)?\b|스폰서|후원사?|협찬사?)", r"\s(?:on|at|for|with|who|which)\s"),
                ("contact", r"담당자?(?=\s*(?:는|은|[:：=]))|\bcontact(?:\s+person)?\b", ""),
                ("audience", r"누구를?\s*(?:부[르를]\S*|초대\S*)|초대\s*대상|참석\s*대상|대상|audience|who(?:'s| is)? invited|invitees?", ""),
                ("name", r"행사\s*(?:명|이름)|event(?:\s*name)?(?=\s*[:：=])|title(?=\s*[:：=])", ""),
                ("venue", r"장소|venue|location|place(?=\s*[:：=])", "")):
            got = _labelled(ln, words, stop) if ln and f not in out else None
            if not got:
                continue
            v, rest = got
            if f == "sponsor" and v:
                v, more = _sponsor(v)
                if more and not re.search(r"\d", more) and len(more.split()) < 5 and "contact" not in out:
                    out["contact"] = more
                elif more:
                    rest += " , " + more
            if v:
                out[f] = v
            ln = rest
        rest_lines.append(ln)
    t = "\n".join(x for x in rest_lines if x)

    d, t = _find_date(t, near)
    if d:
        out["date"] = d.isoformat()
    # money: next to a budget word, or any amount with a currency
    lab = re.search(r"(?:예산|budget)[^\d\n$₩]{0,12}", t, re.I)
    cur_any = "|".join(f"(?:{x})" for x in (_CUR["SGD"], _CUR["USD"], _CUR["KRW"]))
    pat = rf"((?:{cur_any})?\s*(?:{_AMT}\s*)+(?:{cur_any})?)"
    m = re.compile(pat, re.I).match(t, lab.end()) if lab else None
    if not m:
        m = next((x for x in re.finditer(pat, t, re.I) if currency_in(x[0])), None)
    if m and amount(m[0]):
        n = amount(m[0])
        out["budget"] = n
        out["cur"] = currency_in(m[0]) or ("KRW" if n >= 1_000_000 else "USD")
        t = t[:m.start()] + " " + t[m.end():]
    m = re.search(r"(\d[\d,]*)\s*(?:여\s*)?(?:명|people|persons?|guests?|pax|attendees)", t, re.I) or \
        re.search(r"(?:인원|guests?|head\s*count|attendees)\D{0,8}(\d[\d,]*)", t, re.I)
    if m:
        out["guests"] = int(m[1].replace(",", ""))
        t = t[:m.start()] + " " + t[m.end():]
    r = _find_time(t)
    if r:
        out["start"] = hhmm(r[0])
        if r[1] is not None:
            out["end"] = hhmm(r[1])
        out["_pm"] = r[2]
        t = r[3]
    if "venue" not in out:   # '마르코 폴로 706호에서', 'at Marco Polo 706'
        m = re.search(r"([^,.\n]+?)에서(?=\s)", t)
        v = re.split(r"(?:까지|부터|동안|기간|[가-힣]?에|중|날|저녁|오전|오후)\s+", m[1])[-1].strip() if m else ""
        if not re.search(_PLACE, v):
            m = re.search(r"\bat\s+(?:the\s+)?([A-Z][\w&'’-]*(?: +(?:[A-Z0-9][\w&'’/-]*|of|the|and))*)", t)
            v = m[1] if m else ""
        if v:
            out["venue"] = v
    if "name" not in out:
        ko = re.search(rf"((?:[가-힣A-Za-z]+\s+)?(?:{_KIND}))", raw)
        en = re.search(rf"\b((?:(?!the\b|an?\b|our\b|this\b|and\b)[a-z]+\s+)?(?:{_KIND_EN}))\b", raw, re.I)
        if re.search(r"networking|네트워킹", raw, re.I):
            out["name"] = T("party")
        elif ko or en:
            out["name"] = ko[1].strip() if ko else en[1][0].upper() + en[1][1:]
    return out


# ---------------------------------------------------------------- the event itself
def new_event(d: dict, **kw) -> tuple[str, dict]:
    sides = d.setdefault("sides", {})
    ev = {"name": T("new_name"), "cur": "USD", "o": max([e.get("o", 0) for e in sides.values()], default=0) + 1,
          "costs": {}, "run": {}, "todo": {}, "people": {}}
    ev.update(kw)
    eid = P().new_id("e")
    sides[eid] = ev
    return eid, ev


def ordered(rows: dict | None) -> list[tuple[str, dict]]:
    return sorted((rows or {}).items(), key=lambda x: (x[1].get("o", 0), x[0]))


def put_rows(ev: dict, f: str, rows: list[dict]) -> None:
    at = max([r.get("o", 0) for r in ev.setdefault(f, {}).values()], default=0)
    for i, r in enumerate(rows, 1):
        ev[f][P().new_id("r")] = {**r, "o": at + i}


def budget_of(ev: dict) -> dict:
    rows = list((ev.get("costs") or {}).values())
    est = sum(r.get("est") or 0 for r in rows)
    act = sum(r.get("act") or 0 for r in rows)
    expected = sum(r["act"] if r.get("act") is not None else r.get("est") or 0 for r in rows)
    total = amount(ev.get("budget"))
    return {"est": est, "act": act, "expected": expected, "total": total, "left": None if total is None else total - expected}


def cash(v, cur: str) -> str:
    n = docgen.money(v, cur)
    return f"{n}원" if cur == "KRW" and lang() == "ko" else f"{cur} {n}"


def default_costs(ev: dict) -> list[dict]:
    """The usual lines of a hosted reception, as shares of the budget."""
    ko = lang() == "ko"
    items = ((0.60, "Food and drinks (service charge and tax included)", "식음료 (봉사료, 세금 포함)"),
             (0.12, "AV: microphones, screen", "음향, 스크린"), (0.08, "Room setup and furniture", "공간 세팅, 가구"),
             (0.06, "Banners and name tags", "배너, 명찰"), (0.04, "Photographer and staff", "사진, 현장 인력"),
             (0.10, "Contingency", "예비비"))
    total = amount(ev.get("budget"))
    return [{"item": k if ko else e, "est": round(total * s, -1) if total else None, "act": None, "status": "",
             "vendor": "", "note": ""} for s, e, k in items]


def default_run(ev: dict) -> list[dict]:
    a, b = clock(ev.get("start")), clock(ev.get("end"))
    if a is None or b is None or b <= a:
        return []
    ko, sp = lang() == "ko", " ".join(x for x in (ev.get("sponsor"), ev.get("contact")) if x)
    steps = [(0.0, "Doors open, check-in, drinks", "입장, 체크인, 음료", ""),
             (0.25, "Welcome", "환영 인사", ev.get("host") or "")]
    if sp:
        steps.append((0.33, "Sponsor remarks", "스폰서 인사", sp))
    steps += [(0.40, "Networking", "자유 네트워킹", ""), (0.67, "Startup introductions", "스타트업 짧은 소개", ""),
              (0.90, "Closing and group photo", "마무리, 단체 사진", "")]
    return [{"time": hhmm(a + int((b - a) * s / 5 + 0.5) * 5), "what": k if ko else e, "who": w, "note": ""}
            for s, e, k, w in steps]


def default_todo(ev: dict) -> list[dict]:
    ko, day, now = lang() == "ko", P().pdate(ev.get("date")), P().today()
    items = ((21, "Ask the venue for catering and AV quotes", "장소에 케이터링, 음향 견적 요청"),
             (18, "Send invitations", "초대장 보내기"), (18, "Open the RSVP form", "RSVP 폼 열기"),
             (14, "Get logos, speaker names and titles from the sponsor", "스폰서에게 로고, 연사 이름과 직함 받기"),
             (10, "Order banners and name tags", "배너, 명찰 주문"), (4, "Close RSVP and remind guests", "RSVP 마감, 리마인드 보내기"),
             (3, "Give the venue the final head count", "장소에 최종 인원 알리기"), (0, "Photos and check-in on the day", "당일 사진, 체크인"),
             (-2, "Thank-you and follow-up emails", "감사 인사, 후속 메일"))
    out = []
    for n, e, k in items:
        due = day - timedelta(days=n) if day else None
        out.append({"text": k if ko else e, "done": False, "owner": "",
                    "due": max(due, now).isoformat() if due else ""})
    return out


def invitation(d: dict, ev: dict, lg: str) -> str:
    """The invitation, from what is filled in. Nothing is made up: an empty field leaves its line out."""
    day, a, b = P().pdate(ev.get("date")), clock(ev.get("start")), clock(ev.get("end"))
    rsvp = P().pdate(ev.get("rsvp"))
    name, host, sp, who = (str(ev.get(k) or "").strip() for k in ("name", "host", "sponsor", "audience"))
    if lg == "en":
        name, who = str(ev.get("name_en") or "").strip() or name, str(ev.get("audience_en") or "").strip() or who
    out = [name]
    if lg == "ko":
        out.append(" | ".join(x for x in (f"주최 {host}" if host else "", f"메인 스폰서 {sp}" if sp else "") if x))
        out += ["", f"{name}에 초대합니다.", f"{who} 분들을 모십니다." if who else "", ""]
        if day:
            out.append(f"일시  {day.year}년 {day.month}월 {day.day}일 ({'월화수목금토일'[day.weekday()]})"
                       + (f" {hhmm(a)}" + (f" ~ {hhmm(b)}" if b is not None else "") if a is not None else ""))
        if ev.get("venue"):
            out.append(f"장소  {ev['venue']}")
        out += ["", f"{rsvp.month}월 {rsvp.day}일까지 참석 여부를 알려주세요." if rsvp else "참석 여부를 알려주세요."]
    else:
        out.append(" | ".join(x for x in (f"Hosted by {host}" if host else "", f"Main sponsor: {sp}" if sp else "") if x))
        out += ["", f"You are invited to {name}.", f"For {who}." if who else "", ""]
        if day:
            out.append(f"{day:%A, %B} {day.day}, {day.year}"
                       + (f", {ampm(a)}" + (f" to {ampm(b)}" if b is not None else "") if a is not None else ""))
        if ev.get("venue"):
            out.append(str(ev["venue"]))
        out += ["", f"Please RSVP by {rsvp:%B} {rsvp.day}." if rsvp else "Please RSVP."]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(out)).strip()


def on_day(d: dict, t: date) -> list[tuple[str, dict]]:
    """A program's side events that take place on this day."""
    return [(k, ev) for k, ev in ordered(d.get("sides")) if P().pdate(ev.get("date")) == t]


def start_text(ev: dict) -> str:
    return hhmm(clock(ev.get("start")))


def show_door(pid: str, eid: str) -> None:
    """The next time this program's side events are drawn, this one is open at the guest check-in."""
    ss()[f"sd_open_{pid}"], ss()[f"sd_mode_{eid}"] = eid, "g_door"
    ss().setdefault("sd_sec", {})[eid] = "s_guests"


def due_soon(p: dict, t: date, days: int = 14) -> list[tuple[date, dict]]:
    """Event days and open to-dos of a program in the coming days, shaped like stages for the first page."""
    out = []
    for eid, ev in ((p.get("data") or {}).get("sides") or {}).items():
        day = P().pdate(ev.get("date"))
        if day and t < day <= t + timedelta(days=days):   # one that is today heads the page (programs.today_list)
            out.append((day, {"id": eid, "name": ev.get("name") or "", "owner": ""}))
        for rid, r in (ev.get("todo") or {}).items():
            due = P().pdate(r.get("due"))
            if due and not r.get("done") and t <= due <= t + timedelta(days=days):
                out.append((due, {"id": rid, "name": r.get("text") or "", "owner": r.get("owner") or ""}))
    return out


# ---------------------------------------------------------------- Excel
def workbook(ev: dict, lg: str) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter
    i = 1 if lg == "ko" else 0

    def s(k: str) -> str:
        return STR[k][i]

    def safe(v):   # a pasted name that starts like a formula stays text
        return "'" + v if isinstance(v, str) and v and v[0] in "=+-@" else v
    wb = Workbook()
    wb.remove(wb.active)

    def sheet(title, head, rows, widths, money=(), total=None):
        ws = wb.create_sheet(title)
        ws.append(head)
        for r in rows:
            ws.append([safe(v) for v in r])
        for c in ws[1]:
            c.font, c.fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="152C5B")
        for n, w in enumerate(widths, 1):
            ws.column_dimensions[get_column_letter(n)].width = w
        for row in ws.iter_rows(min_row=2):
            for c in row:
                c.alignment = Alignment(vertical="top", wrap_text=True)
                if c.column in money:
                    c.number_format = "#,##0"
        if total and rows:
            n = len(rows) + 1
            ws.append([total] + [f"=SUM({get_column_letter(c)}2:{get_column_letter(c)}{n})" if c in money else None
                                 for c in range(2, len(head) + 1)])
            for c in ws[n + 1]:
                c.font = Font(bold=True)
                c.number_format = "#,##0"
        ws.freeze_panes = "A2"
    b = budget_of(ev)
    info = [(s("f_name"), ev.get("name")), (s("f_date"), ev.get("date")),
            (s("c_time"), " ~ ".join(x for x in (hhmm(clock(ev.get("start"))), hhmm(clock(ev.get("end")))) if x)),
            (s("f_venue"), ev.get("venue")), (s("f_guests"), amount(ev.get("guests"))),
            (f"{s('f_budget')} ({ev.get('cur')})", b["total"]), (s("f_host"), ev.get("host")),
            (s("f_sponsor"), ev.get("sponsor")), (s("f_contact"), ev.get("contact")), (s("f_audience"), ev.get("audience")),
            (s("f_note"), ev.get("note"))]
    sheet(s("s_info"), [s("s_info"), ""], [(k, v) for k, v in info if v not in (None, "")], (24, 60), money=(2,))
    sheet(s("s_budget"), [s("c_item"), f"{s('c_est')} ({ev.get('cur')})", s("c_act"), s("c_status"), s("c_vendor"), s("c_note")],
          [(r.get("item"), r.get("est"), r.get("act"), COST.get(r.get("status") or "", ("", ""))[i], r.get("vendor"), r.get("note"))
           for _, r in ordered(ev.get("costs"))], (40, 18, 16, 14, 24, 36), money=(2, 3), total="합계" if i else "Total")
    sheet(s("s_run"), [s("c_time"), s("c_what"), s("c_who"), s("c_note")],
          [(r.get("time"), r.get("what"), r.get("who"), r.get("note")) for _, r in ordered(ev.get("run"))], (10, 44, 28, 36))
    sheet(s("s_guests"), [s("c_name"), s("c_org"), s("c_type"), s("c_email"), s("c_rsvp"), s("c_came")],
          [(r.get("name"), r.get("org"), r.get("type"), r.get("email"), RSVP.get(r.get("rsvp") or "asked", ("", ""))[i],
            "O" if r.get("came") else "") for _, r in ordered(ev.get("people"))], (24, 30, 16, 32, 14, 10))
    sheet(s("s_todo"), [s("t_done"), s("t_text"), s("t_due"), s("t_owner")],
          [("O" if r.get("done") else "", r.get("text"), r.get("due"), r.get("owner")) for _, r in ordered(ev.get("todo"))],
          (8, 50, 14, 18))
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


# ---------------------------------------------------------------- callbacks
def _doc() -> dict | None:
    w = ss().get("pg_w")
    return w.data if w is not None and isinstance(getattr(w, "data", None), dict) else None


def _ev(eid: str) -> dict | None:
    return ((_doc() or {}).get("sides") or {}).get(eid)


def _redraw() -> None:
    ss()["pg_w"].rebase()   # the data changed outside its boxes: draw them again from it


def cb_read(pid: str, eid: str | None):
    p, d = P(), _doc()
    if d is None:
        return
    key = f"sd_txt_{pid}_{eid or 'new'}"
    f = read_text(ss().get(key) or "", (p.pdate(d.get("start")), p.pdate(d.get("end")), p.today()))
    pm = f.pop("_pm", False)
    if not f:
        ss().pg_flash = ("warning", T("nothing"))
        return
    if "guests" in f:
        f["guests"] = str(f["guests"])
    if "budget" in f:
        f["budget"] = docgen.money(f["budget"], f["cur"])
    if eid:
        _ev(eid).update(f)
    else:
        eid, _ = new_event(d, **f)
        ss()[f"sd_open_{pid}"], ss()["ed_side"] = eid, False     # the menu it was pasted in closes
    ss()[key] = ""
    said = ", ".join(T(FIELDS[k]) for k in FIELDS if k in f)
    ss().pg_flash = ("success", T("filled", x=said) + (" " + T("pm") if pm else ""))
    _redraw()


def cb_blank(pid: str):
    if _doc() is not None:
        ss()[f"sd_open_{pid}"], ss()["ed_side"] = new_event(_doc())[0], False
        _redraw()


def cb_fill(eid: str, f: str):
    ev = _ev(eid)
    if ev is not None and not ev.get(f):
        put_rows(ev, f, {"costs": default_costs, "run": default_run, "todo": default_todo}[f](ev))
        _redraw()


_HEAD = {"name": ("name", "이름", "성명", "성함", "contact", "담당자", "참석자"),
         "org": ("org", "company", "소속", "회사", "기업", "기관"), "type": ("type", "구분", "유형", "category"),
         "email": ("mail", "메일"), "rsvp": ("rsvp", "참석 여부", "참석여부", "참석", "attending")}


def read_people(text: str) -> list[dict]:
    """Rows copied from a sheet (tabs) or typed with commas, as guests."""
    rows = [[c.strip().strip('"') for c in re.split(r"\t" if "\t" in ln else r"[,;]", ln)]
            for ln in str(text or "").replace("\r", "").split("\n") if ln.strip()]
    if not rows:
        return []

    def field(c: str) -> str:   # a header such as 'Company name' is the company: the more telling word first
        c = c.lower()
        return next((f for f in ("email", "org", "type", "rsvp", "name") if any(w in c for w in _HEAD[f])), "")
    heads = [field(c) for c in rows[0]]
    if "@" not in " ".join(rows[0]) and len({h for h in heads if h}) >= min(2, len(rows[0])):
        rows = rows[1:]
    else:
        heads = ["name", "org", "type", "email"]
    out = []
    for r in rows:
        g = {"name": "", "org": "", "type": "", "email": "", "rsvp": "asked", "came": False}
        for i, c in enumerate(r):
            h = "email" if re.fullmatch(r"\S+@\S+\.\S+", c) else heads[i] if i < len(heads) else ""
            if h == "rsvp":
                lo = c.lower()
                g["rsvp"] = "no" if re.search(r"불참|^no|not|declin", lo) else \
                    "yes" if re.search(r"참석|^y|coming|accept|going|^o$|true|확정", lo) else "asked"
            elif h and c and not g[h]:
                g[h] = c
        if g["name"] or g["org"]:
            out.append(g)
    return out


def cb_people(eid: str):
    p, ev, key = P(), _ev(eid), f"sd_ppl_{eid}"
    if ev is None:
        return

    def who(r: dict) -> tuple:
        return (r["email"].lower(),) if r.get("email") else (p.norm(r.get("name")), p.norm(r.get("org")))
    have, new = {who(r) for r in (ev.get("people") or {}).values()}, []
    for r in read_people(ss().get(key)):
        if who(r) not in have:
            have.add(who(r))
            new.append(r)
    put_rows(ev, "people", new)
    ss().pg_flash = ("success", T("g_added", n=len(new))) if new else ("warning", T("g_none"))
    if new:
        ss()[key] = ""
    _redraw()


def cb_partners(eid: str):
    p, ev = P(), _ev(eid)
    if ev is None:
        return
    new = partners_left(ev)
    put_rows(ev, "people", [{"name": x["name"], "org": x["org"], "type": x["type"], "email": x["email"],
                             "rsvp": "asked", "came": False} for x in new])
    ss().pg_flash = ("success", T("g_added", n=len(new)))
    _redraw()


def cb_came(eid: str, rid: str, on: bool):
    r = ((_ev(eid) or {}).get("people") or {}).get(rid)
    if r is not None:
        r["came"] = on
        _redraw()


def cb_walk_in(eid: str, name: str):
    ev = _ev(eid)
    if ev is not None and name.strip():
        put_rows(ev, "people", [{"name": name.strip(), "org": "", "type": "", "email": "", "rsvp": "yes", "came": True}])
        ss()[f"sd_find_{eid}"] = ""
        _redraw()


def cb_delete_side(pid: str, eid: str):
    d = _doc()
    if d and ss().get(f"sd_del_{eid}"):
        (d.get("sides") or {}).pop(eid, None)
        ss().pop(f"sd_open_{pid}", None)
        ss().pg_flash = ("success", T("deleted"))
        _redraw()


def partners_left(ev: dict) -> list[dict]:
    """Partners in Companies that are not on the guest list yet."""
    p = P()
    have = {p.norm(r.get("org")) for r in (ev.get("people") or {}).values() if r.get("org")}
    out = []
    for r in p.API["dir_rows"]("partner") if p.API.get("dir_rows") else []:
        org = p.txt(r.get("Organisation"))
        if org and p.norm(org) not in have:
            have.add(p.norm(org))
            out.append({"org": org, "name": p.txt(r.get("Contact")), "type": p.txt(r.get("Type")), "email": p.txt(r.get("Email"))})
    return out


# ---------------------------------------------------------------- screen
def _rows_table(eid: str, f: str, cols: list[str], show, keep, config: dict, need: str) -> list[dict]:
    """A table over the {id: row} dict `f` of an event. show(row) -> cells, keep(cells) -> row fields; a row
    without its `need` cell is dropped."""
    p, g = P(), ss()["pg_w"].gen

    def rows_of(data: dict) -> list[dict]:
        ev = (data.get("sides") or {}).get(eid) or {}
        return [{"id": rid, **show(r)} for rid, r in ordered(ev.get(f))]

    def to_doc(data: dict, recs: list[dict]) -> None:
        ev = (data.get("sides") or {}).get(eid)
        if ev is None:
            return
        old, out = ev.get(f) or {}, {}
        top = max([r.get("o", 0) for r in old.values()], default=0)
        for i, r in enumerate(recs):
            new = keep(r)
            if not any(new.get(k) for k in need.split("|")):
                continue
            rid = p._rid(r, "r", g, i)
            o = (old.get(rid) or {}).get("o")
            if o is None:
                top += 1
                o = top
            out[rid] = {**(old.get(rid) or {}), **new, "o": o}
        ev[f] = out
    return p.table_box("pg_w", st, f"side_{eid}_{f}", rows_of, ["id"] + cols, to_doc, num_rows="dynamic", hide_index=True,
                       width="stretch", column_config={"id": None, **config})


def _paste_box(pid: str, eid: str | None) -> None:
    st.caption(T("paste_cap"))
    st.text_area(T("paste"), key=f"sd_txt_{pid}_{eid or 'new'}", height=150, placeholder=T("paste_ph"),
                 label_visibility="collapsed")
    with st.container(horizontal=True, vertical_alignment="center"):
        st.button(T("read_fill") if eid else T("read_new"), key=f"sd_read_{pid}_{eid or 'new'}", type="primary",
                  on_click=cb_read, args=(pid, eid))
        if not eid:
            st.button(T("blank"), key=f"sd_blank_{pid}", type="tertiary", on_click=cb_blank, args=(pid,))


def tab(pid: str, d: dict) -> None:
    evs = ordered(d.get("sides"))
    if not evs:
        with ui.card("sd_new"):
            ui.head(T("paste"), T("cap"))
            _paste_box(pid, None)
        return
    ids = [k for k, _ in evs]
    names = {k: e.get("name") or T("new_name") for k, e in evs}
    mem = f"sd_open_{pid}"
    eid = ss().get(mem) if ss().get(mem) in ids else ids[0]
    bar = st.container(horizontal=True, horizontal_alignment="distribute", vertical_alignment="center")
    if len(ids) > 1:
        key = f"sd_pick_{pid}_{ss()['pg_w'].gen}"
        eid = bar.segmented_control("event", ids, default=eid, format_func=lambda x: names.get(x, x), key=key,
                                    required=True, label_visibility="collapsed") or eid
        ss()[mem] = eid
    else:
        ui.section(names[eid], where=bar.container())
    with bar.popover(T("add"), key="ed_side", on_change="rerun"):
        _paste_box(pid, None)
    ev = d["sides"][eid]
    event_view(pid, d, eid, ev)


def event_view(pid: str, d: dict, eid: str, ev: dict) -> None:
    p = P()
    top = st.container(key="sd_nums")   # filled last: the numbers count what was typed in this run
    mem = ss().setdefault("sd_sec", {})
    sec = st.segmented_control("section", SECTIONS, default=mem.get(eid, SECTIONS[0]), format_func=T,
                               key=f"sd_sec_{eid}_{lang()}", required=True, label_visibility="collapsed") or SECTIONS[0]
    mem[eid] = sec
    with ui.card("sd"):
        {"s_info": info_view, "s_budget": budget_view, "s_run": run_view, "s_guests": guests_view, "s_todo": todo_view,
         "s_invite": invite_view}[sec](pid, d, eid, ev)
    if sec == "s_info":
        manage_row(pid, eid, ev)

    people, todo = list((ev.get("people") or {}).values()), list((ev.get("todo") or {}).values())
    b, cur = budget_of(ev), ev.get("cur") or "USD"
    day = p.pdate(ev.get("date"))
    n = (day - p.today()).days if day else None
    want = amount(ev.get("guests"))
    came = sum(1 for r in people if r.get("came"))
    yes = sum(1 for r in people if r.get("rsvp") == "yes")
    nums = [(T("m_when"), "-" if n is None else T("today") if n == 0 else T("past") if n < 0 else T("days", n=n)),
            (T("m_came") if came else T("m_rsvp"), f"{came if came else yes}" + (f" / {want:,.0f}" if want else ""))]
    if b["left"] is not None:
        nums.append((T("m_left") if b["left"] >= 0 else T("m_over"), cash(abs(b["left"]), cur)))
    nums.append((T("m_todo"), f"{sum(1 for r in todo if r.get('done'))} / {len(todo)}"))
    ui.stats(nums, where=top)


def manage_row(pid: str, eid: str, ev: dict) -> None:
    """Under the details: the Excel file, and removing the event."""
    p = P()
    with st.container(horizontal=True, vertical_alignment="center", gap="medium"):
        snap, lg = copy.deepcopy(ev), lang()
        st.download_button(T("x_dl"), lambda: workbook(snap, lg), p.fname(ev.get("name") or T("new_name"), "xlsx"),
                           mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", key=f"sd_x_{eid}",
                           on_click="ignore")
        with st.popover(T("del"), type="tertiary", key="quiet_ed_sd_del"):
            st.checkbox(T("del_ok"), key=f"sd_del_{eid}")
            st.button(T("del"), key=f"sd_delgo_{eid}", on_click=cb_delete_side, args=(pid, eid),
                      disabled=not ss().get(f"sd_del_{eid}"))


def info_view(pid: str, d: dict, eid: str, ev: dict) -> None:
    p = P()

    def box(where, f: str, **kw) -> str:
        return p.text_box("pg_w", where, T("f_" + f), f"side/{eid}/{f}", **kw)
    with st.expander(T("paste"), key=f"ed_side_paste_{eid}"):
        _paste_box(pid, eid)
    c = st.columns([3, 1.5, 1, 1])
    box(c[0], "name")
    p.date_box("pg_w", c[1], T("f_date"), f"side/{eid}/date")
    a, b = box(c[2], "start", placeholder="17:30", help=T("h_time")), box(c[3], "end", placeholder="18:30")
    c = st.columns([3, 1.5, 1.2, 0.8])
    box(c[0], "venue")
    g = box(c[1], "guests")
    m = box(c[2], "budget", help=T("h_money"))
    curs = list(docgen.CURRENCY)
    ev["cur"] = c[3].selectbox(T("f_cur"), curs, index=curs.index(ev.get("cur")) if ev.get("cur") in curs else 1,
                               key=p.wkey("pg_w", f"sd_{eid}_cur"), disabled=bool(p.API.get("viewer") and p.API["viewer"]()))
    bad = [x for x, ok in ((a, clock(a)), (b, clock(b)), (g, amount(g)), (m, amount(m))) if x.strip() and ok is None]
    if bad:
        st.caption(f":red[{T('bad', x=', '.join(bad))}]")
    c = st.columns(4)
    box(c[0], "host")
    box(c[1], "sponsor")
    box(c[2], "contact")
    p.date_box("pg_w", c[3], T("f_rsvp"), f"side/{eid}/rsvp")
    box(st, "audience")
    box(st, "note", area=True, height=90)


def _starter(eid: str, f: str, cap: str) -> None:
    with st.container(key=f"ed_fill_{f}", horizontal=True, vertical_alignment="center"):
        st.button(T("b_fill"), key=f"sd_fill_{eid}_{f}", on_click=cb_fill, args=(eid, f))
        st.caption(T(cap))


def budget_view(pid: str, d: dict, eid: str, ev: dict) -> None:
    p, cur = P(), ev.get("cur") or "USD"
    if not ev.get("costs"):
        _starter(eid, "costs", "b_fill_cap")
    lab = {k: p.L2(v) for k, v in COST.items()}
    inv = {v: k for k, v in lab.items()}

    def show(r: dict) -> dict:
        return {"item": r.get("item"), "est": p.num_text(r.get("est")), "act": p.num_text(r.get("act")),
                "status": lab.get(r.get("status") or "", ""), "vendor": r.get("vendor"), "note": r.get("note")}

    def keep(r: dict) -> dict:
        return {"item": p.txt(r.get("item")), "est": p.amount(r.get("est")), "act": p.amount(r.get("act")),
                "status": inv.get(p.txt(r.get("status")), ""), "vendor": p.txt(r.get("vendor")), "note": p.txt(r.get("note"))}
    recs = _rows_table(eid, "costs", ["item", "est", "act", "status", "vendor", "note"], show, keep,
                       {"item": st.column_config.TextColumn(T("c_item"), width="medium"),
                        "est": p.amount_col(f"{T('c_est')} ({cur})"), "act": p.amount_col(f"{T('c_act')} ({cur})"),
                        "status": st.column_config.SelectboxColumn(T("c_status"), options=[v for v in lab.values() if v], width="small"),
                        "vendor": st.column_config.TextColumn(T("c_vendor"), width="medium"),
                        "note": st.column_config.TextColumn(T("c_note"), width="medium")}, "item|est|act")
    p.unread(recs, "est", "act")
    st.caption(T("b_help"))
    b = budget_of(ev)
    c = st.columns([1, 2.6], vertical_alignment="center")
    sp = p.text_box("pg_w", c[0], f"{T('b_spons')} ({cur})", f"side/{eid}/sponsor_pays", help=T("h_money"))
    nums = [(T("b_plan"), cash(b["est"], cur)), (T("b_act"), cash(b["act"], cur))]
    if amount(sp) is not None:
        nums.append((T("b_ours"), cash(max(0, b["expected"] - amount(sp)), cur)))
    ui.stats(nums, where=c[1])


def run_view(pid: str, d: dict, eid: str, ev: dict) -> None:
    p = P()
    if not ev.get("run"):
        if default_run(ev):
            _starter(eid, "run", "r_fill_cap")
        else:
            st.caption(T("r_need"))

    def keep(r: dict) -> dict:
        t = p.txt(r.get("time"))
        return {"time": hhmm(clock(t)) or t, "what": p.txt(r.get("what")), "who": p.txt(r.get("who")), "note": p.txt(r.get("note"))}
    _rows_table(eid, "run", ["time", "what", "who", "note"], lambda r: {k: r.get(k) for k in ("time", "what", "who", "note")}, keep,
                {"time": st.column_config.TextColumn(T("c_time"), width="small"),
                 "what": st.column_config.TextColumn(T("c_what"), width="large"),
                 "who": st.column_config.TextColumn(T("c_who"), width=240), "note": st.column_config.TextColumn(T("c_note"), width="medium")},
                "what|time")


def guests_view(pid: str, d: dict, eid: str, ev: dict) -> None:
    p = P()
    ss().setdefault(f"sd_mode_{eid}", "g_list")
    mode = st.segmented_control("mode", ("g_list", "g_door"), format_func=T, key=f"sd_mode_{eid}",
                                required=True, label_visibility="collapsed") or "g_list"
    if mode == "g_door":
        with st.container(key="door"):
            door_view(eid, ev)
        return
    left = partners_left(ev)
    with st.container(key="ed_guests", horizontal=True, vertical_alignment="center"):
        with st.popover(T("g_paste")):
            st.caption(T("g_help"))
            st.text_area(T("g_paste"), key=f"sd_ppl_{eid}", height=160, placeholder=T("g_ph"), label_visibility="collapsed")
            st.button(T("g_go"), key=f"sd_pplgo_{eid}", type="primary", on_click=cb_people, args=(eid,))
        if left:
            st.button(T("g_dir", n=len(left)), key=f"sd_dir_{eid}", type="tertiary", on_click=cb_partners, args=(eid,))
    lab = {k: p.L2(v) for k, v in RSVP.items()}
    inv = {v: k for k, v in lab.items()}
    _rows_table(eid, "people", ["name", "org", "type", "email", "rsvp", "came"],
                lambda r: {"name": r.get("name"), "org": r.get("org"), "type": r.get("type"), "email": r.get("email"),
                           "rsvp": lab.get(r.get("rsvp") or "asked"), "came": bool(r.get("came"))},
                lambda r: {"name": p.txt(r.get("name")), "org": p.txt(r.get("org")), "type": p.txt(r.get("type")),
                           "email": p.txt(r.get("email")), "rsvp": inv.get(p.txt(r.get("rsvp")), "asked"), "came": p.flag(r.get("came"))},
                {"name": st.column_config.TextColumn(T("c_name")), "org": st.column_config.TextColumn(T("c_org")),
                 "type": st.column_config.TextColumn(T("c_type"), width="small"), "email": st.column_config.TextColumn(T("c_email")),
                 "rsvp": st.column_config.SelectboxColumn(T("c_rsvp"), options=list(lab.values()), width="small"),
                 "came": st.column_config.CheckboxColumn(T("c_came"), width="small")}, "name|org")


def door_view(eid: str, ev: dict) -> None:
    """Checking guests in at the door, on a phone: search, one big button per guest, walk-ins too."""
    rows = [(k, r) for k, r in ordered(ev.get("people")) if r.get("rsvp") != "no" or r.get("came")]
    st.html(f'<p class="u-note door-n">{ui.esc(T("d_count", n=sum(1 for _, r in rows if r.get("came")), m=len(rows)))}</p>')
    q = st.text_input(T("d_find"), key=f"sd_find_{eid}", placeholder=T("d_find_ph"), type="search",
                      label_visibility="collapsed").strip()
    if q:
        rows = [(k, r) for k, r in rows if q.lower() in f"{r.get('name')} {r.get('org')}".lower()]
    elif not rows:
        st.caption(T("d_empty"))
    rows.sort(key=lambda x: bool(x[1].get("came")))   # who is still missing first
    with st.container(key="lines_door", gap=None):
        for rid, r in rows[:30]:
            with st.container(key=f"line_{rid}", horizontal=True, vertical_alignment="center", horizontal_alignment="distribute"):
                name, org = r.get("name") or r.get("org") or "", r.get("org") if r.get("name") else ""
                st.html(ui.row(name, org, chevron=False, left=ui.dot("", "green") if r.get("came") else ""))
                st.button(T("d_undo") if r.get("came") else T("d_in"), key=f"sd_in_{eid}_{rid}", on_click=cb_came,
                          args=(eid, rid, not r.get("came")), type="tertiary" if r.get("came") else "secondary")
    if len(rows) > 30:
        st.caption(T("d_more", n=len(rows) - 30))
    if q:
        if not rows:
            st.caption(T("d_none"))
        st.button(T("d_walk", x=q), key=f"sd_walk_{eid}", on_click=cb_walk_in, args=(eid, q))


def todo_view(pid: str, d: dict, eid: str, ev: dict) -> None:
    p = P()
    if not ev.get("todo"):
        _starter(eid, "todo", "t_fill_cap")
    _rows_table(eid, "todo", ["done", "text", "due", "owner"],
                lambda r: {"done": bool(r.get("done")), "text": r.get("text"), "due": p.pdate(r.get("due")), "owner": r.get("owner")},
                lambda r: {"done": p.flag(r.get("done")), "text": p.txt(r.get("text")), "due": p.iso(r.get("due")), "owner": p.txt(r.get("owner"))},
                {"done": st.column_config.CheckboxColumn(T("t_done"), width=72), "text": st.column_config.TextColumn(T("t_text"), width=560),
                 "due": st.column_config.DateColumn(T("t_due"), format="YYYY-MM-DD", width=130),
                 "owner": st.column_config.TextColumn(T("t_owner"), width=150)},
                "text")


def invite_view(pid: str, d: dict, eid: str, ev: dict) -> None:
    st.caption(T("i_cap"))
    p, a, b = P(), *st.columns(2)
    p.text_box("pg_w", a, T("i_name_en"), f"side/{eid}/name_en", placeholder=str(ev.get("name") or ""))
    p.text_box("pg_w", b, T("i_aud_en"), f"side/{eid}/audience_en", placeholder=T("i_aud_ph"))
    ui.head("English", where=a)
    a.code(invitation(d, ev, "en"), language=None, wrap_lines=True)
    ui.head("한국어", where=b)
    b.code(invitation(d, ev, "ko"), language=None, wrap_lines=True)
