"""People to reach out to for a program: who is going to its event, how we know, what to send them, where it stands.

The Companies directory keeps one contact per partner. Here there can be many people per company, most of whom
never answer, so each program has a document of its own (kind `people`, same id as the program):
{"event": {name, start, end}, "people": {id: row}, "words <sender>": [four shared parts of a message]}. Rows are
keyed by id, and each sender's words have a key of their own, so two people marking different rows at
the same moment both keep their change (programs.merge3). Once someone is worth keeping, `cb_partner` copies them
into the directory, which stays the one place for contact details.

Finding people: a keyword is looked up in public web results only (ai.search_linkedin). LinkedIn itself is never
opened or read by the app, because collecting from a signed-in account breaks its terms and can get the account
restricted. What someone sees there themselves they can paste, as links or as text.
"""
from __future__ import annotations

import csv
import io
import re
import uuid
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote, unquote

import pandas as pd
import streamlit as st
import streamlit.components.v1 as components

import ai
import company
import programs
import ui
from i18n import lang

SEND = components.declare_component("cohort_send", path=str(Path(__file__).parent / "send"))
PASTE = components.declare_component("cohort_paste", path=str(Path(__file__).parent / "paste"))

STR = {
    "title": ("People to reach", "연락할 사람"),
    "cap": ("People who are going to {e}. Send the message, then mark where it stands.",
            "{e}에 오는 사람들이에요. 메시지를 보내고 어디까지 됐는지 표시하세요."),
    "send": ("Send one by one", "한 명씩 보내기"), "send_back": ("Back to the list", "명단으로"),
    "add": ("Add a person", "사람 추가"), "import": ("Import", "가져오기"),
    "add_cap": ("Paste the link of their LinkedIn post. The date it was written is read from the link.",
                "LinkedIn 글 링크를 붙여넣으면 글을 쓴 날짜를 링크에서 읽어요."),
    "f_name": ("Name", "이름"), "f_company": ("Company", "회사"), "f_title": ("Title", "직함"),
    "f_post": ("Link to their post", "글 링크"), "f_linkedin": ("LinkedIn profile", "LinkedIn 프로필"),
    "f_email": ("Email", "이메일"), "pick": ("Choose", "고르기"), "f_fits": ("Startups to introduce", "소개할 스타트업"), "f_note": ("Notes", "메모"),
    "go_add": ("Add to the list", "명단에 넣기"), "need": ("Type a name first.", "이름을 먼저 적어주세요."),
    "added": ("{n} added.", "{n}명을 넣었어요."), "dup": ("Already on the list: {n}", "이미 명단에 있어요: {n}"),
    "old": ("This post is from {d}, so it may be about an earlier event. Check before you write to them.",
            "{d}에 쓴 글이라 지난 행사 이야기일 수 있어요. 연락하기 전에 확인하세요."),
    "imp_t": ("Import a sheet", "엑셀 가져오기"),
    "imp_cap": ("Excel or CSV with a header row. People already on the list are skipped.",
                "제목 줄이 있는 엑셀이나 CSV면 돼요. 이미 있는 사람은 건너뛰어요."),
    "imp_done": ("{n} added, {d} already on the list.", "{n}명을 넣었어요. {d}명은 이미 있었어요."),
    "imp_bad": ("No name column was found in this file.", "이 파일에서 이름 열을 찾지 못했어요."),
    "imp_fail": ("This file could not be read.", "이 파일을 읽지 못했어요."),
    "find": ("LinkedIn search", "LinkedIn 검색"),
    "kw": ("Keyword", "검색어"), "go_find": ("Search", "찾기"), "open_li": ("Open on LinkedIn", "LinkedIn에서 열기"),
    "find_cap": ("Search looks at public web results only, so recent posts are often missing. To see the newest posts, "
                 "open the search on LinkedIn and paste what you find below.",
                 "찾기는 웹에 공개된 결과만 보여줘서 최근 글은 빠질 때가 많아요. 최신 글은 LinkedIn에서 열어 보고 아래에 붙여넣으세요."),
    "find_free": ("1. Open the search on LinkedIn (newest posts of the last month; sign in there first).  \n"
                  "2. Scroll down as far as you want to read, then select all (⌘A) and copy (⌘C).  \n"
                  "3. Paste it below (⌘V). Everyone on the page is listed with their title, company and link.  \n"
                  "On a phone a whole page is hard to copy: paste links to posts instead (⋯ on a post, copy link).",
                  "1. LinkedIn에서 열기를 누르세요. 최근 한 달 글이 최신순으로 나와요. LinkedIn에 먼저 로그인하세요.  \n"
                  "2. 보고 싶은 만큼 아래로 내린 다음, 전체 선택(⌘A)하고 복사(⌘C)하세요.  \n"
                  "3. 아래 칸에 붙여넣으세요(⌘V). 화면에 있던 사람이 직함, 회사, 링크와 함께 한 번에 정리돼요.  \n"
                  "휴대폰에서는 화면 전체를 복사하기 어려워요. 글의 ⋯ 메뉴에서 링크를 복사해 붙여넣으세요."),
    "p_links": ("{n} profiles in it", "프로필 {n}개가 들어 있어요"), "p_chars": ("{n} characters", "{n}자"),
    "here": ("{n} already on the list were left out.", "이미 명단에 있는 {n}명은 뺐어요."),
    "all_here": ("Everyone in this is already on the list ({n}).", "여기 있는 {n}명은 모두 이미 명단에 있어요."),
    "need_links": ("Nobody was found in this. Copy the whole results page, or the links to posts from their ⋯ menu.",
                   "여기에서 사람을 찾지 못했어요. 검색 결과 화면 전체나, 글의 ⋯ 메뉴에서 복사한 링크를 붙여넣어 주세요."),
    "no_author": ("{n} links do not say who wrote the post. Paste that person's profile link instead.",
                  "링크 {n}개는 누가 썼는지 알 수 없어요. 그 사람의 프로필 링크를 붙여넣어 주세요."),
    "paste_free": ("Paste the page or links", "복사한 화면이나 링크 붙여넣기"),
    "paste_free_ph": ("The results page copied as it is, or links to posts and profiles", "검색 결과 화면을 그대로 복사한 것, 또는 글이나 프로필 링크"),
    "finding": ("Searching…", "찾는 중이에요…"),
    "go_paste": ("Pick out the people", "사람 뽑기"),
    "paste_none": ("Nobody was found in this.", "여기에서 사람을 찾지 못했어요."),
    "paste_long": ("This is too long to read at once. Paste about half of it.", "한 번에 읽기에는 너무 길어요. 절반쯤 나눠서 붙여넣어 주세요."),
    "find_none": ("No public results for this keyword. Try another one, or open it on LinkedIn.",
                  "공개된 결과가 없어요. 다른 검색어를 쓰거나 LinkedIn에서 열어보세요."),
    "find_err": ("The search did not work: {x}", "찾기가 되지 않았어요: {x}"),
    "found": ("Found {n}. Tick who to add. Check the post before you write to them.",
              "{n}명을 찾았어요. 넣을 사람을 고르세요. 연락하기 전에 글을 꼭 확인하세요."),
    "c_pick": ("Add", "넣기"), "c_date": ("Written", "쓴 날짜"), "c_says": ("What it says", "내용"), "c_link": ("Link", "링크"), "go_link": ("Open", "열기"),
    "go_found": ("Add the ticked people", "고른 사람 명단에 넣기"), "clear": ("Clear", "지우기"),
    "the_event": ("the event", "행사"), "program": ("Program", "프로그램"), "event": ("Event", "행사 정보"), "ev_name": ("Event name", "행사 이름"),
    "ev_start": ("First day", "시작일"), "ev_end": ("Last day", "종료일"),
    "ev_cap": ("Used in the first search and in the messages. Posts from more than nine months before the first day are "
               "marked as old.", "첫 검색어와 메시지에 쓰여요. 시작일보다 아홉 달 넘게 전에 쓴 글은 오래된 글로 표시해요."),
    "close": ("Close", "닫기"), "more_menu": ("Event, sender and export", "행사 정보, 보내는 사람, 내보내기"),
    "li_find": ("Find on LinkedIn", "LinkedIn에서 이름 찾기"),
    "search": ("Name, company or startup", "이름, 회사, 스타트업 검색"), "all": ("All", "전체"),
    "empty_t": ("Nobody here yet", "아직 아무도 없어요"),
    "empty": ("Import a sheet or add a person.", "엑셀을 가져오거나 사람을 추가하세요."),
    "none": ("Nobody matches.", "맞는 사람이 없어요."), "more": ("Show {n} more", "{n}명 더 보기"),
    "post": ("Source", "근거"), "posted": ("posted {d}", "{d} 작성"), "li": ("Open LinkedIn", "LinkedIn 열기"),
    "mail": ("Email", "메일 쓰기"), "mark": ("Mark as contacted", "연락함으로 표시"),
    "edit": ("Edit", "수정"), "save": ("Save", "저장"), "del": ("Remove", "삭제"),
    "del_ok": ("Remove this person", "이 사람을 명단에서 지울게요"),
    "partner": ("Save as partner", "파트너로 등록"),
    "partner_new": ("{n} is now the contact for {o} in Companies.", "회사 정보의 {o} 담당자로 {n} 님을 넣었어요."),
    "partner_note": ("{o} already has a contact, so {n} was added to its notes.",
                     "{o}에는 이미 담당자가 있어서 {n} 님은 메모에 넣었어요."),
    "need_co": ("Add their company first.", "회사를 먼저 적어주세요."),
    "asked": ("Asked to meet them", "만나고 싶다고 한 곳"), "maybe": ("May fit", "맞을 만한 곳"),
    "f_status": ("Status", "연락 상태"), "f_message": ("Message", "메시지"), "sender": ("Sender", "보내는 사람"), "by": ("Sent by", "보낸 사람"), "by_x": ("Sent by {n}", "{n} 보냄"), "export": ("Export", "내보내기"), "csv": ("Download the list (CSV)", "명단 받기 (CSV)"),
    "sender_cap": ("The name the messages start with.", "메시지 첫머리에 들어가는 이름이에요."),
}
FIELDS = ("name", "title", "company", "linkedin", "email", "source", "posted", "asked", "maybe", "message", "status", "note")
# Words in a column header, tried in this order: the telling ones first ('LinkedIn 메시지' is a message, not a profile).
_HEAD = [("", ("순위", "부스", "목적", "참가 근거", "linkedin 상태")),
         ("message", ("메시지", "message")), ("asked", ("만나고 싶", "asked")), ("maybe", ("맞을", "맞는", "maybe", "소개할")),
         ("status", ("상태", "status")), ("posted", ("날짜", "date", "posted")), ("source", ("글 링크", "근거 링크", "source", "post")),
         ("email", ("mail", "메일")), ("linkedin", ("linkedin", "프로필")), ("title", ("직함", "직책", "title", "role")),
         ("company", ("회사", "소속", "company", "organi")), ("name", ("이름", "성명", "name")),
         ("note", ("메모", "note", "비고"))]
STATUS = {"": "", "미연락": "", "not contacted": "", "연락함": "Contacted", "회신 받음": "Replied", "미팅 확정": "Meeting set",
          "보류": "On hold"}
STATUSES = ("", "Contacted", "Replied", "Meeting set", "On hold")
SLOT, KIND = "ppl_w", "people"
PASTE_MAX = 60_000   # characters read at once
PAGE = 40            # people drawn at once


def ss():
    return st.session_state


def T(key: str, **kw) -> str:
    s = STR[key][1 if lang() == "ko" else 0]
    return s.format(**kw) if kw else s


# ---------------------------------------------------------------- reading what people paste (no Streamlit)
def post_date(url: str) -> str:
    """The day a LinkedIn post was written. The long number in its link starts with the time in milliseconds."""
    m = re.search(r"(?:activity|share|ugcPost)[:\-](\d{19})", str(url or ""))
    return datetime.fromtimestamp((int(m.group(1)) >> 22) / 1000, timezone.utc).date().isoformat() if m else ""


def looks_old(posted: str, start: str) -> bool:
    """Written more than nine months before the event starts: most likely about an earlier one."""
    try:
        return (date.fromisoformat(str(start)[:10]) - date.fromisoformat(str(posted)[:10])).days > 270
    except ValueError:
        return False


def web(url) -> str:
    """Only http(s) links are ever turned into buttons."""
    u = str(url or "").strip()
    if re.match(r"(?:www\.)?linkedin\.com/", u, re.I):
        u = "https://" + u
    return u if re.match(r"https?://[^\s]+$", u, re.I) else ""


def clean(row: dict) -> dict:
    r = {f: str(row.get(f) or "").strip() if f == "message" else " ".join(str(row.get(f) or "").split()) for f in FIELDS}
    r["linkedin"], r["source"] = web(r["linkedin"]), web(r["source"])
    if "/search/" in r["linkedin"]:   # a search, not a profile: the card offers its own
        r["linkedin"] = ""
    r["posted"] = post_date(r["source"]) or r["posted"][:10]
    r["status"] = STATUS.get(r["status"].lower(), r["status"] if r["status"] in STATUSES else "")
    return r


def _profile(r: dict) -> str:
    m = re.search(r"linkedin\.com/in/([^/?#]+)", r.get("linkedin") or "", re.I)
    return m.group(1).lower() if m else ""


def same(a: dict, b: dict) -> bool:
    pa, pb = _profile(a), _profile(b)
    if pa and pb:
        return pa == pb
    return (a["name"].lower(), company.name_key(a["company"])) == (b["name"].lower(), company.name_key(b["company"]))


def add_rows(people: dict, rows: list[dict]) -> tuple[int, int]:
    """(added, already there)"""
    n = dup = 0
    for raw in rows:
        r = clean(raw)
        if not r["name"]:
            continue
        if any(same(r, x) for x in people.values()):
            dup += 1
            continue
        people[f"p{uuid.uuid4().hex[:10]}"] = {**r, "at": len(people)}
        n += 1
    return n, dup


def field_of(head) -> str:
    t = " ".join(str(head or "").lower().split())
    return next((f for f, words in _HEAD if any(w in t for w in words)), "")


def read_sheet(data: bytes, filename: str) -> list[dict] | None:
    """Every sheet with a name column, as rows. None when there is none. Links behind a cell's text are used."""
    tables = []
    if filename.lower().endswith(".csv"):
        tables.append(list(csv.reader(io.StringIO(data.decode("utf-8-sig")))))
    else:
        from openpyxl import load_workbook
        for ws in load_workbook(io.BytesIO(data)).worksheets:
            tables.append([[c.hyperlink.target if c.hyperlink and c.hyperlink.target else c.value for c in r]
                           for r in ws.iter_rows()])
    out, found = [], False
    for rows in tables:
        heads = [field_of(c) for c in rows[0]] if rows else []
        if "name" not in heads:
            continue
        found = True
        for r in rows[1:]:
            d: dict = {}
            for f, v in zip(heads, r):
                if f and v is not None and not d.get(f):
                    d[f] = v
            out.append(d)
    return out if found else None


# ---------------------------------------------------------------- people in links, search results and pasted text
_LINK = re.compile(r"https?://(?:[a-z]{2,3}\.)?linkedin\.com/(?:in|posts|feed/update)/[^\s\"'<>)\]]+", re.I)


def _handle(url: str) -> str:
    """The author's profile name in a post or profile link."""
    m = (re.search(r"linkedin\.com/in/([^/?#]+)", url, re.I)
         or re.search(r"linkedin\.com/posts/([^/?#_]+)_", url, re.I)
         or re.search(r"linkedin\.com/posts/([^/?#]+?)-(?:activity|share|ugcPost)-", url, re.I))
    return unquote(m.group(1)) if m else ""


def _handle_name(handle: str) -> str:
    """jane-doe-5669a3147 -> Jane Doe"""
    words = [w for w in handle.split("-") if w and not re.search(r"\d", w)]
    return " ".join(w[:1].upper() + w[1:] for w in words)


def _title_name(title: str, url: str) -> str:
    """The person's name in the title a search engine shows for a LinkedIn page, or ''."""
    t = re.sub(r"\s*[|\-–]\s*LinkedIn\s*$", "", " ".join(str(title or "").split()), flags=re.I)
    if "/in/" in url:
        return re.split(r"\s+[-–|]\s+", t)[0].strip()
    for pat in (r"^(.{2,60}?) on LinkedIn\b", r"^(.{2,60}?)[’']s? Post\b", r"\|\s*([^|]{2,60}?)(?: posted on the topic)?$"):
        m = re.search(pat, t, re.I)
        if m:
            return m.group(1).strip()
    return ""


def from_link(url: str, title: str = "") -> dict | None:
    """A row for one LinkedIn link. None when it does not say who wrote it (company pages, articles, searches)."""
    url = web(url.rstrip(".,;"))
    handle = _handle(url) if url and _LINK.match(url) else ""
    name = _title_name(title, url) or _handle_name(handle)
    if not handle or not name:
        return None
    post = "/in/" not in url
    return {"name": name, "linkedin": f"https://www.linkedin.com/in/{quote(handle)}", "source": url if post else "",
            "posted": post_date(url), "says": "" if name == title else title}


def from_hits(hits: list[dict], picks: list[dict]) -> list[dict]:
    """Rows for search results. `picks` is what the model read in them. A pick counts only when its link is one of
    the results, so nobody can be made up."""
    said = {str(p.get("url") or "").rstrip("/"): p for p in picks}
    out: dict = {}
    for x in hits:
        r = from_link(x["url"], x.get("title", ""))
        if not r:
            continue
        p = said.get(x["url"].rstrip("/"))
        if p:
            r.update({f: str(p[f]) for f in ("name", "title", "company", "says") if p.get(f)})
        r["sure"] = bool(p)
        k = _profile(r)
        if k not in out or (r["sure"], r["posted"]) > (out[k]["sure"], out[k]["posted"]):
            out[k] = r
    return sorted(out.values(), key=lambda r: (r["sure"], r["posted"]), reverse=True)


def from_links(text: str) -> list[dict]:
    rows: dict = {}
    for u in _LINK.findall(text):
        r = from_link(u)
        if r:
            rows.setdefault(_profile(r), {**r, "sure": True})
    return list(rows.values())


def age_date(age: str, today: date) -> str:
    """'3d', '2w', '1mo', '2주' next to a post -> about which day it was written."""
    m = re.match(r"\s*(\d+)\s*(mo|개월|달|[mhdwy]|분|시간|일|주|년)", str(age or ""), re.I)
    if not m:
        return ""
    days = {"mo": 30, "개월": 30, "달": 30, "d": 1, "일": 1, "w": 7, "주": 7, "y": 365, "년": 365}.get(m.group(2).lower(), 0)
    return (today - timedelta(days=min(int(m.group(1)), 100) * days)).isoformat()


def from_text(text: str, found: list[dict], today: date) -> list[dict]:
    """Rows for people the model read in pasted text, keeping only names that really are in it."""
    flat = " ".join(text.lower().split())
    return [{**{f: str(p.get(f) or "") for f in ("name", "title", "company", "says")}, "linkedin": "", "source": "",
             "posted": age_date(p.get("age"), today), "sure": True}
            for p in found if str(p.get("name") or "").strip() and " ".join(str(p["name"]).lower().split()) in flat]


# A results page copied as it is. LinkedIn writes how far away someone is ("• 3rd+") right after the name of whoever
# wrote a post, and of everyone in a people search, but not after people only mentioned in a text or after company
# pages. So that mark is what makes a line a person. The layout may change any day: what is not recognised stays empty.
_DEG = re.compile(r"(?:^|\s*[•·]\s*|\s)(?:1st|2nd|3rd\s?\+?|[123]촌(?:\s?(?:\+|이상))?)(?:\s+degree connection)?(?=\s*(?:$|[•·]))", re.I)
_TAG = re.compile(r"\s*<(https?://[^>\s]+)>")
_AGE = re.compile(r"^(\d+\s*(?:mo|yr|[mhdwy]|분|시간|일|주|개월|달|년))(?:\s*(?:전|ago))?\s*(?:$|[•·])", re.I)
_NOISE = re.compile(r"^(?:[•·|\-–]|premium.*|verified.*|인증.*|프리미엄.*|view .*(?:profile|graphic link).*|.*프로필 보기|status is .*|feed post.*|follow(?:ing)?|"
                    r"connect|message|팔로우|팔로잉|1촌 맺기|일촌 맺기|메시지|(?:he|she|they)/\S+|out of network|\(?you\)?|open to work|hiring|influencer)$", re.I)
_MORE = re.compile(r"^(?:follow|connect|message|팔로우|1촌 맺기|일촌 맺기|메시지|like|comment|repost|send|추천|댓글|퍼가기|보내기|feed post.*|\d[\d,]*(?: (?:comments?|reposts?|reactions?).*)?|"
                   r"…?\s*(?:more|더보기|see more)|visible to .*|.*(?:ago|전) • .*)$", re.I)


_END = re.compile(r"^(?:like|추천|feed post.*|피드 게시물.*|reactions?|반응)$", re.I)   # where a post stops
_FIRM = re.compile(r"^[\d.,]+[KM만천]?\s*(?:followers|팔로워|명 팔로우)|^팔로워\s*[\d.,]+", re.I)   # under a company's name, which starts its own post


def job(headline: str) -> tuple[str, str]:
    """('VP Product', 'Acme') for 'VP Product at Acme | Speaker'. The company only when the line says so itself."""
    h = " ".join(str(headline or "").split())
    m = re.match(r"(.{2,90}?)(?:,)?\s+(?:at|@)\s*(?=[^a-z\s])(.+)$", h)
    if not m or re.search(r"[|•·]", m[1]):
        return h[:120], ""
    return m[1].strip(" ,"), re.split(r"\s*(?:[|•·;,…(]|\s[-–—]\s|\.\s|\s(?:and|&)\s(?=.*\b(?:at|@)\b))", m[2])[0].strip(" .")[:80]


def from_page(text: str, today: date) -> list[dict]:
    """Everyone in a copied results page, in its order, each once. Links come along as 'Jane Doe <https://…>'."""
    raw = [x for x in (" ".join(y.split()) for y in str(text or "").splitlines()) if x]
    plain, links = [], []
    for x in raw:
        links.append(_TAG.findall(x))
        plain.append(_TAG.sub("", x).strip())
    heads = []   # (line of the name, line of the mark, name)
    for i, x in enumerate(plain):
        m = _DEG.search(x)
        if not m or len(x) > 160:
            continue
        name, at = x[:m.start()].strip(" •·"), i
        if not name or _NOISE.match(name):
            name = ""
            for j in range(i - 1, max(-1, i - 6), -1):
                if plain[j] and not _NOISE.match(plain[j]) and not _DEG.search(plain[j]):
                    name, at = plain[j], j
                    break
        name = re.sub(r"\s*[,(]?\s*(?:he/him|she/her|they/them)\)?$", "", name, flags=re.I).strip(" ,")
        if not (2 <= len(name) <= 60) or re.search(r"[:!?]|https?|\d{3}", name) or re.match(r"linkedin (?:member|회원)", name, re.I):
            continue
        if heads and heads[-1][2] == name and i - heads[-1][1] <= 6:   # the same mark, written again for screen readers
            heads[-1] = (heads[-1][0], i, name)
            continue
        while at and plain[at - 1] == name:
            at -= 1
        heads.append((at, i, name))
    out: dict = {}
    for k, (at, i, name) in enumerate(heads):
        end = heads[k + 1][0] if k + 1 < len(heads) else len(plain)
        end = next((j - (1 if _FIRM.search(plain[j]) else 0) for j in range(i + 1, end) if _END.match(plain[j]) or _FIRM.search(plain[j])), end)
        rest = [j for j in range(i + 1, end) if plain[j] and plain[j] != name and not _NOISE.match(plain[j])]
        urls = [u for j in range(max(0, at - 1), min(end, i + 3)) for u in links[j]]
        prof = next((u for j in range(at, i + 1) for u in links[j] if "/in/" in u), "")
        post = next((u for u in urls + [u for j in range(i, end) for u in links[j]] if "/in/" not in u), "")
        line = next((j for j in rest[:2] if not _AGE.match(plain[j]) and not _MORE.match(plain[j])), None)
        now = next((plain[j].split(":", 1)[1] for j in rest[:6] if re.match(r"(?:current|현재)\s*:", plain[j], re.I)), "")
        age = next((_AGE.match(plain[j])[1] for j in rest[:4] if _AGE.match(plain[j])), "")
        title, firm = job(plain[line]) if line is not None else ("", "")
        if now and job(now)[1] and not firm:
            title, firm = job(now)
        body = [plain[j] for j in rest if j != line and not _AGE.match(plain[j]) and not _MORE.match(plain[j])]
        r = {"name": name, "title": title, "company": firm, "linkedin": f"https://www.linkedin.com/in/{quote(_handle(prof))}" if prof else "",
             "source": post, "posted": post_date(post) or age_date(age, today), "says": " ".join(body)[:300] if age else "", "sure": True}
        out.setdefault(_profile(r) or (name.lower(), company.name_key(firm)), r)
    return list(out.values())


def from_names(text: str) -> list[dict]:
    """People behind the links of a page in a layout we do not know: their name and profile only, not ticked."""
    rows: dict = {}
    for x in str(text or "").splitlines():
        for m in re.finditer(r"([^<>]*)<(https?://[^>\s]+/in/[^>\s]+)>", x):
            r, name = from_link(m[2]), " ".join(m[1].split()).strip(" •·,")
            if r and 2 <= len(name) <= 60 and not _NOISE.match(name):
                rows.setdefault(_profile(r), {**r, "name": name, "sure": False})
    return list(rows.values())


def fresh(rows: list[dict], people: dict) -> tuple[list[dict], int]:
    """(those not on the list yet, how many are). Somebody with a listed name whose company we cannot compare is
    shown but not ticked."""
    new, here = [], 0
    for r in rows:
        if any(same({**r, "company": r.get("company") or ""}, x) for x in people.values() if x["company"] or _profile(x)):
            here += 1
            continue
        twin = any(r["name"].lower() == x["name"].lower() for x in people.values())
        new.append({**r, "sure": r["sure"] and not twin})
    return new, here


def event_of(program: dict) -> dict:
    """What we know about a program's event before anyone fills it in: 'CES 2027 대전통합관' -> 'CES 2027'."""
    name = str(program.get("name") or "").strip()
    m = re.match(r"(.*?\b20\d\d)\b", name)
    return {"name": m.group(1) if m else name, "start": "", "end": ""}


def first_day(ev: dict) -> str:
    """The event's first day, or the start of the year in its name while nobody has filled it in."""
    y = re.search(r"\b20\d\d\b", ev.get("name") or "")
    return ev.get("start") or (f"{y.group(0)}-01-01" if y else "")


def when(ev: dict) -> str:
    """', Jan 6-9' for the end of a message, or ''."""
    try:
        a = date.fromisoformat(ev.get("start") or "")
        b = date.fromisoformat(ev.get("end") or "") if ev.get("end") else a
    except ValueError:
        return ""
    first = f"{a:%b} {a.day}"
    return f", {first}" if b <= a else f", {first}-{b.day}" if b.month == a.month else f", {first} - {b:%b} {b.day}"


def split(v) -> list[str]:
    return [x.strip() for x in str(v or "").split(",") if x.strip()]


def draft(r: dict, sender: str, ev: dict, startups: int = 0, line=None) -> str:
    """The message as imported, or a first one about the single best startup. LinkedIn takes at most 300 characters
    with an invitation, so the startup's own line (`line(name)`) and the post are left out when they do not fit."""
    if r.get("message"):
        return r["message"]
    first, show = (r["name"].split() or ["there"])[0], ev.get("name") or "the event"
    saw = f"I saw your post about {show}. " if "linkedin.com" in r.get("source", "") else ""
    asked, maybe = split(r.get("asked")), split(r.get("maybe"))
    one, firm = (asked + maybe + [""])[0], r["company"] or "you"
    what = " ".join(str((line(one) if line and one else "") or "").split()).rstrip(".")
    fit = f"hopes to meet {firm}" if asked else f"may be a good fit for {firm}"   # only say so when it did ask
    team = f"{startups} startups" if startups > 1 else "startups"
    end = f" Could you spare 20 minutes{when(ev).replace(',', '', 1)}, or point me to the right person?"
    msg = ""
    for post, about, name in ((saw, what, one), (saw, "", one), ("", "", one), ("", "", "")):
        about = f" ({about})" if about else ""
        pitch = f" One of them, {name}{about}, {fit}." if name else ""
        msg = f"Hi {first}, {post}I'm {sender}, supporting {team} at {show}.{pitch}{end}"
        if len(msg) <= 300:
            break
    return msg[:300]


# ---------------------------------------------------------------- the open list
def _w():
    pid = ss().get("ppl_pid") or ""
    return programs.wc(SLOT, KIND, pid or "main", parent=pid, default={"people": {}})


def _people() -> dict:
    return _w().data.setdefault("people", {})


def _event() -> dict:
    return {**event_of(ss().get("ppl_program") or {}), **(_w().data.get("event") or {})}


def _save() -> None:
    _w().save("People")


def cb_event():
    s = ss()
    a, b = s.get("ppl_ev_start"), s.get("ppl_ev_end")
    _w().data["event"] = {"name": " ".join(str(s.get("ppl_ev_name") or "").split()), "start": a.isoformat() if a else "",
                          "end": b.isoformat() if b else ""}
    _save()


def cb_status(pid: str, value: str | None = None, key: str = ""):
    r = _people().get(pid)
    if r is not None:
        r["status"] = value if value is not None else ss().get(key) or ""
        r["by"] = (r.get("by") or owner(r) or str(ss().get("ppl_sender") or "").split(" at ")[0]) if r["status"] else ""
        _save()


def cb_send(on: bool):
    """The sending screen has an address of its own (?send=1), so a phone that reloads the page comes back to it."""
    if on:
        st.query_params["send"] = "1"
        programs.API["edit_on"]()
    else:
        st.query_params.pop("send", None)


def first_of(r: dict) -> int:
    """Place among the people chosen to be written to first (1, 2, …), 0 for everyone else."""
    return int(r.get("first") or 0) if str(r.get("first") or "").isdigit() else 0


def in_order(people: dict) -> list[tuple[str, dict]]:
    """Who to write to, in turn: the chosen ones, then companies our startups asked for, then the rest."""
    return sorted(people.items(), key=lambda kr: (first_of(kr[1]) or 10**6, not kr[1]["asked"], kr[1].get("at", 0)))


FROM = re.compile(r"\bI'm ([^\n,.]{1,40}?) at ")


def owner(r: dict) -> str:
    """Whose part of the list someone is in: the name their message was written for, or nothing."""
    m = FROM.search(r.get("message") or "")
    return r.get("own") or (m[1] if m else "")


def signed(msg: str, name: str) -> str:
    """How a message ends when it is signed by `name`: "Jay", "Jay Park", or nothing."""
    last = msg.rstrip().rsplit("\n", 1)[-1].strip()
    return last if name and (last == name or last.startswith(f"{name} ")) and len(last) <= 40 else ""


def named(msg: str, name: str, sign: str = "") -> str:
    """The same message from another sender: "I'm … at" and the name it is signed with. Nobody else's name changes."""
    m = FROM.search(msg)
    if not m or not name or m[1] == name:
        return msg
    end = signed(msg, m[1])
    if end:
        msg = msg.rstrip()[:-len(end)] + (sign or name)
    return msg[:m.start(1)] + name + msg[m.end(1):]


# A message in the usual form is: greeting / opening / introduction + the startup / request / closing. Everything but
# the greeting and the startup is the sender's own, and is written once for all of their people.
def pieces(msg: str) -> tuple[list, list] | None:
    """([greeting, startup], [opening, introduction, request, closing]), or nothing for a text in another form."""
    ps = msg.strip().split("\n\n")
    cut = re.search(r"(?<=\S) (?=(?:One|Two|Three) of them\b)", ps[2]) if len(ps) == 5 else None
    return ([ps[0], ps[2][cut.end():]], [ps[1], ps[2][:cut.start()], ps[3], ps[4]]) if cut else None


def usual(msgs: list[tuple[str, str]], me: str) -> tuple[list, list]:
    """From (owner, message) pairs: the shared parts `me` starts from, and per part every wording they may replace.
    A part somebody rewrote for one person is not among them, so it stays."""
    by: dict = {}
    for own, msg in msgs:
        got = pieces(msg)
        if got:
            for i, x in enumerate(got[1]):
                by.setdefault(own, [Counter() for _ in range(4)])[i][x] += 1
    if not by:
        return [], []
    top = {own: [c.most_common(1)[0][0] for c in cs] for own, cs in by.items()}
    base = top.get(me) or top[max(by, key=lambda o: sum(by[o][0].values()))]
    return base, [{t[i] for t in top.values()} for i in range(4)]


def segments(msg: str, known: list) -> list:
    """The message as texts and, where the sender's own words go, the number of the part."""
    got = pieces(msg) if known else None
    if not got:
        return [msg]
    (hi, fit), own = got
    a, b, c, d = (i if x in known[i] else x for i, x in enumerate(own))
    return [f"{hi}\n\n", a, "\n\n", b, f" {fit}\n\n", c, "\n\n", d]


def note_of(r: dict, name: str) -> str:
    """The note of an invitation; a long sender's name may not push it over 300 characters."""
    t = named(r.get("short") or "", name)
    return t if len(t) <= 300 else t.replace("Do you have 20 minutes", "Free for 20 minutes").replace("know who I should ask", "know who to ask")


def apply_words(doc: dict, op: dict) -> bool:
    """A sender's own wording of the shared parts; an empty list goes back to the usual one."""
    who, new = " ".join(str(op.get("who") or "").split())[:20], op.get("words")
    if not who or not isinstance(new, list) or len(new) not in (0, 4):
        return False
    new, key = [str(x).strip()[:600] for x in new], f"words {who}"
    if (doc.get(key) or []) == new:
        return False
    doc[key] = new
    return True


def apply_sent(people: dict, ops: list, done: list, name: str = "", doc: dict | None = None) -> bool:
    """Presses from the sending screen; each is applied once, and never over an answer already noted."""
    changed = False
    for op in ops:
        if not isinstance(op, dict) or op.get("id") in done:
            continue
        done.append(op.get("id"))
        if "words" in op:
            changed = (doc is not None and apply_words(doc, op)) or changed
            continue
        r, to = people.get(op.get("pid")), op.get("to")
        if r is None or to not in ("", "Contacted") or r["status"] not in ("", "Contacted") or r["status"] == to:
            continue
        r["status"], r["by"], changed = to, name if to else "", True
        if str(op.get("msg") or "").strip():
            f = "short" if op.get("short") else "message"
            was = FROM.search(r.get(f) or "")   # kept under the name it was written for
            own = owner(r)
            r[f] = named(str(op["msg"]).strip()[:2000], was[1] if was else "", signed(r.get(f) or "", was[1] if was else ""))
            if own and owner(r) != own:   # their own introduction need not say "I'm … at"
                r["own"] = own
    return changed


def _send(people: dict, ev: dict, sender: str, n_startups: int) -> None:
    s, ro = ss(), programs.API["viewer"]()
    done, val = s.setdefault("ppl_sent", []), s.get("ppl_send")
    val = val if isinstance(val, dict) else {}
    me = " ".join(str(val.get("me") or "").split())[:20]
    if me:
        sender = f"{me} at {sender.split(' at ', 1)[1]}" if " at " in sender else me
        s.ppl_sender = sender
    if not ro and apply_sent(people, val.get("ops") or [], done, me, _w().data):
        _save()
        people = _people()
    sign = next((x for x in (signed(r.get("message") or "", me) for r in people.values() if owner(r) == me) if x), "") if me else ""
    base, known = usual([(owner(r), named(r["message"], me, sign)) for r in people.values() if r.get("message") and not r["status"]], me)
    rows = []
    for pid, r in in_order(people):
        who = split(r["asked"]) + split(r["maybe"])
        msg = named(draft(r, sender, ev, n_startups, _line), me, sign)
        rows.append({"id": pid, "name": r["name"], "sub": " · ".join(x for x in (r["title"], r["company"]) if x),
                     "fit": next((x for x in who if f"One of them, {x}" in msg), ""), "msg": msg,   # for a page opened before an update
                     "seg": segments(msg, known), "short": note_of(r, me),
                     "own": owner(r), "sure": bool(r["linkedin"]),
                     "link": r["linkedin"] or find_link(r), "first": first_of(r) > 0, "sent": bool(r["status"])})
    guess = (programs.API["me"]().split("@")[0].split() or [""])[0]
    with st.container(key="ppl_send_box"):
        SEND(data={"program": s.get("ppl_pid") or "main", "people": rows, "acks": done[-400:], "ro": ro, "lang": lang(),
                   "event": ev["name"], "me": me, "base": base, "words": _w().data.get(f"words {me}") or [], "guess": guess if guess.isascii() and guess != "someone" else "",
                   "tally": Counter(r.get("by") or "" for r in people.values() if r["status"] and r.get("by")).most_common()},
             key="ppl_send", default=None)


def find_link(r: dict) -> str:
    return "https://www.linkedin.com/search/results/people/?keywords=" + quote(f"{r['name']} {r['company']}".strip())


def cb_add():
    s = ss()
    r = {f: s.get(f"ppl_new_{f}") for f in ("name", "company", "title", "linkedin", "email", "note")}
    r["source"], r["maybe"] = s.get("ppl_new_post"), ", ".join(s.get("ppl_new_fits") or [])
    if not str(r["name"] or "").strip():
        s.pg_flash = ("warning", T("need"))
        return
    n, _ = add_rows(_people(), [r])
    if not n:
        s.pg_flash = ("info", T("dup", n=r["name"]))
        return
    _save()
    posted = clean(r)["posted"]
    s.pg_flash = ("warning", T("old", d=posted)) if looks_old(posted, first_day(_event())) else ("success", T("added", n=1))
    for f in ("name", "company", "title", "linkedin", "email", "note", "post"):
        s[f"ppl_new_{f}"] = ""
    s["ppl_new_fits"] = []


def cb_import():
    f = ss().get("ppl_file")
    if not f:
        return
    try:
        rows = read_sheet(f.getvalue(), f.name)
    except Exception:  # noqa: BLE001  (not a workbook, or not text)
        ss().pg_flash = ("error", T("imp_fail"))
        return
    if rows is None:
        ss().pg_flash = ("warning", T("imp_bad"))
        return
    n, dup = add_rows(_people(), rows)
    if n:
        _save()
    ss().pg_flash = ("success" if n else "info", T("imp_done", n=n, d=dup))


def cb_edit(pid: str):
    r = _people().get(pid)
    if r is None:
        return
    new = {f: ss().get(f"ppl_e_{f}_{pid}", r.get(f, "")) for f in ("name", "title", "company", "linkedin", "email", "note",
                                                                 "message")}
    if not str(new["name"] or "").strip():
        ss().pg_flash = ("warning", T("need"))
        return
    if new["message"] == ss().get(f"ppl_draft_{pid}"):   # left as written for them: keep writing it from their details
        new["message"] = ""
    r.update(clean({**r, **new}))
    _save()


def cb_delete(pid: str):
    if ss().get(f"ppl_delok_{pid}"):
        _people().pop(pid, None)
        _save()


def _show_found(rows: list[dict], none: str) -> None:
    s = ss()
    s.ppl_found = {"pid": s.get("ppl_pid"), "rows": rows, "n": (s.get("ppl_found") or {}).get("n", 0) + 1} if rows else None
    if not rows:
        s.pg_flash = ("info", T(none))


def cb_paste():
    ss().ppl_finding = True   # a message above the box must not fold it up
    s, val = ss(), ss().get("ppl_paste") or {}
    text = str(val.get("text") or "") if isinstance(val, dict) else ""
    if not text or val.get("id") == (s.get("ppl_read") or {}).get("read"):
        return
    s.ppl_read = {"read": val.get("id"), "ok": False}
    rows = from_page(text, date.today()) or from_names(text) or from_links(text)
    if not rows and text.strip():
        if not ai.available():
            n = len(_LINK.findall(text))
            ss().pg_flash = ("info", T("no_author", n=n) if n else T("need_links"))
            return
        if len(text) > PASTE_MAX:
            ss().pg_flash = ("warning", T("paste_long"))
            return
        try:
            with st.spinner(T("finding")):
                rows = from_text(text, ai.people_in_text(text, _event()["name"]), date.today())
        except Exception as e:  # noqa: BLE001  (key, network or quota)
            ss().pg_flash = ("error", T("find_err", x=str(e)[:200]))
            return
    new, here = fresh(rows, _people())
    _show_found(new, "paste_none")
    if rows:
        s.ppl_read["ok"] = True
        lost = sum(1 for u in _LINK.findall(text) if not from_link(u)) if "<http" not in text else 0
        if here:
            s.pg_flash = ("info", T("here" if new else "all_here", n=here))
        elif lost:
            s.pg_flash = ("info", T("no_author", n=lost))


def cb_find():
    ss().ppl_finding = True   # a message above the box must not fold it up
    q = " ".join(str(ss().get("ppl_kw") or "").split())
    if not q:
        return
    try:
        with st.spinner(T("finding")):
            rows = from_hits(*ai.search_linkedin(q))
    except Exception as e:  # noqa: BLE001
        ss().pg_flash = ("error", T("find_err", x=str(e)[:200]))
        return
    _show_found(rows, "find_none")


def cb_clear_found():
    ss().ppl_found = None


def cb_more():
    ss().ppl_shown = ss().get("ppl_shown", PAGE) + PAGE


def cb_partner(pid: str):
    r = _people().get(pid)
    if r is None:
        return
    if not r["company"]:
        ss().pg_flash = ("warning", T("need_co"))
        return
    kept = programs.API["save_contact"](r)
    ss().pg_flash = ("success", T("partner_new" if kept else "partner_note", n=r["name"], o=r["company"]))


# ---------------------------------------------------------------- the page
def cb_pick(pid: str):
    ss().ppl_sel = pid


def cb_finder():
    ss().ppl_finding = not ss().get("ppl_finding")


def _actions(bar, people: dict, startups: list[str], ev: dict) -> None:
    """At the right of the title: settings and export behind the dots, then sending and the three ways to add people."""
    ro = programs.API["viewer"]()
    if people:
        bar.button(T("send"), key="ppl_send_go", type="primary" if ro else "secondary", on_click=cb_send, args=(True,))
    with bar.popover("", icon=":material/more_horiz:", help=T("more_menu"), key="dots_ppl"):
        if not ro:
            with st.form("ppl_event", border=False):
                ui.head(T("event"), T("ev_cap"))
                st.text_input(T("ev_name"), value=ev["name"], key="ppl_ev_name")
                for f in ("start", "end"):
                    st.date_input(T(f"ev_{f}"), value=date.fromisoformat(ev[f]) if ev[f] else None, key=f"ppl_ev_{f}")
                st.form_submit_button(T("save"), type="primary", on_click=cb_event)
        ui.head(T("sender"), T("sender_cap"))
        st.text_input(T("sender"), key="ppl_sender", label_visibility="collapsed")
        if people:
            out = io.StringIO()
            w = csv.writer(out)
            w.writerow(FIELDS + ("sent by",))
            for r in people.values():
                # a cell that starts like a formula is kept as text when the file is opened in Excel
                w.writerow([("'" + v if v[:1] in "=+-@" else v) for v in (str(r.get(f) or "") for f in FIELDS + ("by",))])
            ui.head(T("export"))
            st.download_button(T("csv"), out.getvalue().encode("utf-8-sig"), "people.csv", mime="text/csv",
                               on_click="ignore", key="ppl_csv")
    if ro:
        return
    with bar.popover(T("import")):
        ui.head(T("imp_t"), T("imp_cap"))
        st.file_uploader(T("imp_t"), type=["xlsx", "csv"], key="ppl_file", on_change=cb_import, label_visibility="collapsed", max_upload_size=ui.MAX_UPLOAD)
    bar.button(T("find"), key="ppl_finder", on_click=cb_finder)
    with bar.popover(T("add"), type="primary"):
        st.caption(T("add_cap"))
        st.text_input(T("f_post"), key="ppl_new_post", placeholder="https://www.linkedin.com/posts/…")
        for f in ("name", "company", "title", "linkedin", "email"):
            st.text_input(T(f"f_{f}"), key=f"ppl_new_{f}")
        st.multiselect(T("f_fits"), startups, key="ppl_new_fits", placeholder=T("pick"))
        st.text_input(T("f_note"), key="ppl_new_note")
        st.button(T("go_add"), key="ppl_add", type="primary", on_click=cb_add)


def _finder(ev: dict) -> None:
    """Keyword search, pasting, and the people found, waiting to be ticked."""
    s, on = ss(), ai.available()
    with ui.card("find"):
        top = st.container(horizontal=True, horizontal_alignment="distribute", vertical_alignment="center")
        ui.head(T("find"), where=top)
        top.button(T("close"), key="ppl_finder_x", type="tertiary", on_click=cb_finder)
        s.setdefault("ppl_kw", f'"{ev["name"]}" attending' if ev["name"] else "")
        if not on:
            st.markdown(T("find_free"))
        row = st.container(horizontal=True, vertical_alignment="bottom")
        kw = row.text_input(T("kw"), key="ppl_kw").strip()
        if on:   # costs money per search, so it is only there once a key is set
            row.button(T("go_find"), key="ppl_find", type="primary", on_click=cb_find, disabled=not kw)
        row.link_button(T("open_li"), f"https://www.linkedin.com/search/results/content/?keywords={quote(kw)}"
                        "&datePosted=%22past-month%22&sortBy=%22date_posted%22", type="secondary" if on else "primary",
                        disabled=not kw)
        if on:
            st.caption(T("find_cap"))
        words = {"label": T("paste_free"), "ph": T("paste_free_ph"), "go": T("go_paste"), "links": STR["p_links"][lang() == "ko"],
                 "chars": STR["p_chars"][lang() == "ko"], "wait": T("finding")}
        PASTE(data={"words": words, "lang": lang(), **(s.get("ppl_read") or {})}, key="ppl_paste", default=None, on_change=cb_paste)
        found = s.get("ppl_found")
        if not found or found["pid"] != s.get("ppl_pid"):
            return
        ui.head(T("found", n=len(found["rows"])))
        df = pd.DataFrame([{"pick": r["sure"] and not looks_old(r["posted"], first_day(ev)), "name": r["name"],
                            "about": " · ".join(x for x in (r.get("title"), r.get("company")) if x), "posted": r["posted"],
                            "says": r.get("says", ""), "link": r["source"] or r["linkedin"] or None} for r in found["rows"]])
        out = st.data_editor(df, hide_index=True, key=f"ppl_ed_{found['n']}", width="stretch",
                             disabled=["name", "about", "posted", "says", "link"],
                             column_config={"pick": st.column_config.CheckboxColumn(T("c_pick"), width=50),
                                            "name": T("f_name"), "about": T("f_title"), "posted": T("c_date"),
                                            "says": st.column_config.TextColumn(T("c_says"), width="large"),
                                            "link": st.column_config.LinkColumn(T("c_link"), display_text=T("go_link"))})
        acts = st.container(horizontal=True, vertical_alignment="center")
        if acts.button(T("go_found"), key="ppl_found_add", type="primary", disabled=not out["pick"].any()):
            rows = [{**r, "note": r.get("says", "")[:300]} for r, on_ in zip(found["rows"], out["pick"]) if on_]
            n, dup = add_rows(_people(), rows)
            if n:
                _save()
            s.ppl_found, s.pg_flash = None, ("success" if n else "info", T("imp_done", n=n, d=dup))
            st.rerun()
        acts.button(T("clear"), key="ppl_found_clear", type="tertiary", on_click=cb_clear_found)


def _line(name: str) -> str:
    """The startup's English one-liner from Companies, or nothing."""
    api = programs.API
    for r in api["dir_rows"]("startup"):
        if api["norm"](name) in {api["norm"](n) for n in (api["dir_name"]("startup", r), r.get("Company (EN)"),
                                                          r.get("Company (KR)")) if n}:
            return str(r.get("One-liner") or "").strip()
    return ""


def _person(pid: str, r: dict, sender: str, ev: dict, n_startups: int, where) -> None:
    """The open person: who they are and why, the message ready to copy, and the ways to send it."""
    ro, label = programs.API["viewer"](), programs.API["outreach_label"]
    with ui.card("ppl_open", where):
        top = st.container(horizontal=True, horizontal_alignment="distribute", vertical_alignment="center")
        ui.head(r["name"], " · ".join(x for x in (r["title"], r["company"]) if x), where=top.container())
        key = f"ppl_st_{pid}_{r['status']}"
        top.selectbox(T("f_status"), STATUSES, index=STATUSES.index(r["status"]), key=key, format_func=label, width=150,
                      label_visibility="collapsed", on_change=cb_status, args=(pid, None, key), disabled=ro)
        about = [(T("by"), r["by"])] if r["status"] and r.get("by") else []
        about += [(T(f), r[f]) for f in ("asked", "maybe") if r[f]] + ([(T("f_note"), r["note"])] if r["note"] else [])
        if about:
            ui.facts(about)
        if looks_old(r["posted"], first_day(ev)):
            st.warning(T("old", d=r["posted"]))
        msg = draft(r, sender, ev, n_startups, _line)
        ss()[f"ppl_draft_{pid}"] = "" if r["message"] else msg
        st.code(msg, language=None, wrap_lines=True)
        foot = st.container(horizontal=True, horizontal_alignment="distribute", vertical_alignment="center")
        acts, more = (foot.container(horizontal=True, vertical_alignment="center", width="content") for _ in range(2))
        mail = re.fullmatch(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", r["email"])
        if r["linkedin"]:
            acts.link_button(T("li"), r["linkedin"], type="primary")
        else:
            acts.link_button(T("li_find"), find_link(r), type="secondary" if mail else "primary")
        if mail:
            acts.link_button(T("mail"), f"mailto:{r['email']}?subject={quote(ev['name'])}&body={quote(msg)}",
                             type="secondary" if r["linkedin"] else "primary")
        if not ro and not r["status"]:
            acts.button(T("mark"), key=f"ppl_mark_{pid}", on_click=cb_status, args=(pid, "Contacted"))
        if r["source"]:
            more.link_button(T("post") + (f" ({T('posted', d=r['posted'])})" if r["posted"] else ""), r["source"],
                             type="tertiary")
        if ro:
            return
        more.button(T("partner"), key=f"ppl_pt_{pid}", type="tertiary", on_click=cb_partner, args=(pid,))
        with more.popover(T("edit"), type="tertiary", key=f"ppl_edit_{pid}"):
            with st.form(f"ppl_form_{pid}", border=False):
                for f in ("name", "title", "company", "linkedin", "email", "note"):
                    st.text_input(T(f"f_{f}"), value=r[f], key=f"ppl_e_{f}_{pid}")
                st.text_area(T("f_message"), value=r["message"] or msg, key=f"ppl_e_message_{pid}")
                st.form_submit_button(T("save"), type="primary", on_click=cb_edit, args=(pid,))
            st.checkbox(T("del_ok"), key=f"ppl_delok_{pid}")
            st.button(T("del"), key=f"red_ppl_del_{pid}", on_click=cb_delete, args=(pid,),
                      disabled=not ss().get(f"ppl_delok_{pid}"))


def page():
    s = ss()
    for fk in ("flash", "pg_flash"):
        flash = s.pop(fk, None)
        if flash and flash[0] == "success":
            st.toast(flash[1])
        elif flash:
            getattr(st, flash[0])(flash[1])
    progs = {p["id"]: p["data"] for p in programs.Docs().list("program", with_data=True)}
    top = st.container(horizontal=True, horizontal_alignment="distribute", vertical_alignment="center")
    finder = st.container()
    bar = st.container(horizontal=True, horizontal_alignment="distribute", vertical_alignment="center")
    scope = bar.container(horizontal=True, vertical_alignment="center", width="content")
    if progs:
        at = s.get("ppl_pid") if s.get("ppl_pid") in progs else next(iter(progs))
        if len(progs) > 1:
            names = ui.distinct({i: progs[i].get("name") or i for i in sorted(progs)})
            at = scope.selectbox(T("program"), list(progs), index=list(progs).index(at), key="ppl_prog", width=250,
                                 label_visibility="collapsed", format_func=lambda i: names.get(i, i))
        if at != s.get("ppl_pid"):   # another program: its own list, event and first keyword
            for k in ("ppl_kw", "ppl_found", "ppl_shown", "ppl_ev_name", "ppl_ev_start", "ppl_ev_end", "ppl_sel"):
                s.pop(k, None)
        s.ppl_pid, s.ppl_program = at, {"name": progs[at].get("name")}
    else:
        s.ppl_pid, s.ppl_program = "", {}
    people, ev = _people(), _event()
    if "ppl_sender" not in s:
        s.ppl_sender = s.get("or_sender") or "Jay at Plug and Play"
    if people and st.query_params.get("send"):
        if programs.API["viewer"]() and programs.API["edit_on"]():
            st.rerun()
        with top.container(key="ppl_send_top", horizontal=True, horizontal_alignment="distribute", vertical_alignment="center"):
            ui.title(T("send"))
            st.button(T("send_back"), key="ppl_send_x", type="tertiary", on_click=cb_send, args=(False,))
        _send(people, ev, s.ppl_sender.strip() or "Jay", len(progs.get(s.ppl_pid, {}).get("startups") or []))
        if s.pop("_pg_rerun", False):
            st.rerun()
        return
    ui.title(T("title"), T("cap", e=ev["name"] or T("the_event")), where=top)
    mine = progs.get(s.ppl_pid, {}).get("startups") or []
    startups = sorted(mine) or sorted({n for n in (programs.API["dir_name"]("startup", r) for r in programs.API["dir_rows"]("startup")) if n})
    _actions(top.container(horizontal=True, vertical_alignment="center", width="content"), people, startups, ev)
    if s.get("ppl_finding") and not programs.API["viewer"]():
        with finder:
            _finder(ev)
    if not people:
        with ui.card("ppl_none"):
            ui.empty(T("empty_t"), T("empty"))
        return
    label, counts = programs.API["outreach_label"], Counter(r["status"] for r in people.values())
    flt = scope.segmented_control("status", ("*",) + STATUSES, key="ppl_flt", default="*", label_visibility="collapsed",
                                  required=True, format_func=lambda o: f"{T('all')} {len(people)}" if o == "*" else
                                  f"{label(o)} {counts.get(o, 0)}") or "*"
    q = bar.text_input(T("search"), key="ppl_q", icon=":material/search:", placeholder=T("search"), type="search",
                       live="300ms", label_visibility="collapsed", width=280).strip().lower()
    rows = [(k, r) for k, r in people.items() if (flt == "*" or r["status"] == flt)
            and (not q or any(q in str(r[f]).lower() for f in ("name", "company", "title", "asked", "maybe", "note")) or q in str(r.get("by") or "").lower())]
    rows.sort(key=lambda kr: (not kr[1]["asked"], kr[1].get("at", 0)))   # companies our startups asked for come first
    if not rows:
        with ui.card("ppl_none"):
            ui.empty(T("none"))
        return
    shown = rows[:s.setdefault("ppl_shown", PAGE)]
    cur = ui.picked("ppl_sel", [k for k, _ in shown])
    left, right = st.columns([5, 7], gap="medium")
    with ui.picks("ppl", len(shown) + (len(rows) > len(shown)), left):
        for pid, r in shown:
            sent_by = T("by_x", n=r["by"]) if r["status"] and r.get("by") else ""
            body = ui.pick_row(r["name"], " · ".join(x for x in (sent_by, r["title"], r["company"]) if x), "", ui.avatar(r["name"]),
                               programs.API["outreach_dot"](r["status"]), pid == cur)
            ui.tap(f"ppl_{pid}", body, r["name"], cb_pick, (pid,))
        if len(rows) > len(shown):
            st.button(T("more", n=min(PAGE, len(rows) - len(shown))), key="ppl_more", type="tertiary", on_click=cb_more,
                      width="stretch")
    _person(cur, people[cur], s.ppl_sender.strip() or "Jay", ev, len(mine), right)
    if s.pop("_pg_rerun", False):
        st.rerun()
